"""Checklist rules without a database (F-07-T1; task #71; PRD #70 req. 1, 2; BR-ASM-010, BR-ASM-011;
tech spec #70 §Testing T1; inv#9): ``plan_save`` (in place while unused, the next version once used,
removal only by deactivation, options only on a choice question, the caps), ``not_ready`` / ``ready``
and ``copy_for_next``. Every question and option text is invented (inv#8)."""

import pytest

from app.core.errors import AppError
from app.modules.checklists import rules
from app.modules.checklists.rules import Option, Question


def _current() -> list[Question]:
    return [
        Question(
            key=11,
            text="Invented question about skin type",
            kind=rules.SINGLE_CHOICE,
            required=True,
            sort_order=1,
            options=(Option(101, "Invented dry", sort_order=1), Option(102, "Invented oily", sort_order=2)),
        ),
        Question(key=12, text="Invented free question", kind=rules.FREE_TEXT, sort_order=2),
        Question(key=13, text="Invented yes or no", kind=rules.YES_NO, sort_order=3),
    ]


def _same() -> list[Question]:
    """The payload that lists every question and option unchanged."""
    return [
        Question(
            key=11,
            text="Invented question about skin type",
            kind=rules.SINGLE_CHOICE,
            required=True,
            options=(Option(101, "Invented dry"), Option(102, "Invented oily")),
        ),
        Question(key=12, text="Invented free question", kind=rules.FREE_TEXT),
        Question(key=13, text="Invented yes or no", kind=rules.YES_NO),
    ]


def _refused(current, payload, *, used=False) -> AppError:
    with pytest.raises(AppError) as caught:
        rules.plan_save(current, payload, used=used)
    return caught.value


def test_the_uses_and_kinds():
    assert rules.ENABLED_USES == ("reception_intake",)
    assert set(rules.USES) == {"reception_intake", "consultation"}
    assert rules.KINDS == ("single_choice", "multiple_choice", "free_text", "yes_no")
    assert rules.CHOICE_KINDS == ("single_choice", "multiple_choice")


def test_an_unused_version_is_changed_in_place():
    payload = _same()
    payload[1] = Question(key=12, text="Invented free question, reworded", kind=rules.FREE_TEXT)
    plan = rules.plan_save(_current(), payload, used=False)
    assert plan.changed and plan.create_next is False
    assert [q.key for q in plan.questions] == [11, 12, 13]
    assert plan.questions[1].text == "Invented free question, reworded"


def test_a_used_version_is_never_changed_and_the_change_goes_to_the_next_version():
    payload = _same()
    payload.append(Question(key=None, text="Invented new question", kind=rules.FREE_TEXT))
    plan = rules.plan_save(_current(), payload, used=True)
    assert plan.changed and plan.create_next is True
    assert [q.key for q in plan.questions] == [11, 12, 13, None]
    assert [q.sort_order for q in plan.questions] == [1, 2, 3, 4]


def test_a_save_with_nothing_changed_writes_nothing_even_on_a_used_version():
    for used in (False, True):
        plan = rules.plan_save(_current(), _same(), used=used)
        assert plan.changed is False and plan.create_next is False


def test_reordering_is_a_change_and_numbers_the_order_from_the_list():
    payload = _same()
    payload.reverse()
    plan = rules.plan_save(_current(), payload, used=False)
    assert plan.changed
    assert [(q.key, q.sort_order) for q in plan.questions] == [(13, 1), (12, 2), (11, 3)]


def test_a_left_out_question_is_refused_question_missing():
    error = _refused(_current(), _same()[:2])
    assert (error.code, error.status_code, error.field) == ("question_missing", 422, "questions")
    assert error.details == {"question_keys": [13]}


def test_a_left_out_option_is_refused_option_missing():
    payload = _same()
    payload[0] = Question(
        key=11,
        text="Invented question about skin type",
        kind=rules.SINGLE_CHOICE,
        required=True,
        options=(Option(101, "Invented dry"),),
    )
    error = _refused(_current(), payload)
    assert (error.code, error.field) == ("option_missing", "questions[0].options")
    assert error.details == {"option_keys": [102]}


def test_removal_is_deactivation_and_a_deactivated_question_and_option_are_kept():
    payload = _same()
    payload[0] = Question(
        key=11,
        text="Invented question about skin type",
        kind=rules.SINGLE_CHOICE,
        required=True,
        options=(Option(101, "Invented dry"), Option(102, "Invented oily", is_active=False)),
    )
    payload[2] = Question(key=13, text="Invented yes or no", kind=rules.YES_NO, is_active=False)
    plan = rules.plan_save(_current(), payload, used=True)
    assert plan.create_next
    assert plan.questions[2].is_active is False
    assert [(o.key, o.is_active) for o in plan.questions[0].options] == [(101, True), (102, False)]


def test_options_on_a_free_text_or_yes_no_question_are_refused():
    for kind in (rules.FREE_TEXT, rules.YES_NO):
        payload = _same()
        payload.append(
            Question(key=None, text="Invented other", kind=kind, options=(Option(None, "Invented a"),))
        )
        error = _refused(_current(), payload)
        assert (error.code, error.field) == ("options_not_allowed", "questions[3].options"), kind


def test_a_choice_question_turned_free_text_keeps_its_options_only_deactivated():
    payload = _same()
    payload[0] = Question(
        key=11,
        text="Invented question about skin type",
        kind=rules.FREE_TEXT,
        options=(Option(101, "Invented dry"), Option(102, "Invented oily")),
    )
    assert _refused(_current(), payload).code == "options_not_allowed"
    payload[0] = Question(
        key=11,
        text="Invented question about skin type",
        kind=rules.FREE_TEXT,
        options=(Option(101, "Invented dry", is_active=False), Option(102, "Invented oily", is_active=False)),
    )
    plan = rules.plan_save(_current(), payload, used=False)
    assert plan.questions[0].kind == rules.FREE_TEXT
    assert all(not o.is_active for o in plan.questions[0].options)


def test_an_unknown_kind_an_unknown_key_and_a_repeated_key_are_refused():
    payload = _same()
    payload[1] = Question(key=12, text="Invented free question", kind="slider")
    error = _refused(_current(), payload)
    assert (error.code, error.field) == ("invalid_value", "questions[1].kind")

    payload = _same()
    payload.append(Question(key=999, text="Invented stranger", kind=rules.FREE_TEXT))
    error = _refused(_current(), payload)
    assert (error.code, error.field) == ("invalid_value", "questions[3].question_key")

    payload = _same()
    payload.append(Question(key=12, text="Invented twin", kind=rules.FREE_TEXT))
    assert _refused(_current(), payload).code == "invalid_value"

    payload = _same()
    payload[0] = Question(
        key=11,
        text="Invented question about skin type",
        kind=rules.SINGLE_CHOICE,
        options=(Option(101, "Invented dry"), Option(102, "Invented oily"), Option(555, "Invented stray")),
    )
    error = _refused(_current(), payload)
    assert (error.code, error.field) == ("invalid_value", "questions[0].options[2].option_key")


def test_an_empty_question_text_or_option_label_is_required():
    payload = _same()
    payload[1] = Question(key=12, text="   ", kind=rules.FREE_TEXT)
    error = _refused(_current(), payload)
    assert (error.code, error.field) == ("required", "questions[1].text")
    payload = _same()
    payload.append(
        Question(key=None, text="Invented new", kind=rules.SINGLE_CHOICE, options=(Option(None, " "),))
    )
    error = _refused(_current(), payload)
    assert (error.code, error.field) == ("required", "questions[3].options[0].label")


def test_texts_are_trimmed():
    payload = _same()
    payload.append(
        Question(
            key=None,
            text="  Invented spaced  ",
            kind=rules.MULTIPLE_CHOICE,
            options=(Option(None, " Invented x "),),
        )
    )
    plan = rules.plan_save(_current(), payload, used=False)
    assert plan.questions[3].text == "Invented spaced"
    assert plan.questions[3].options[0].label == "Invented x"


def test_the_caps():
    many = [
        Question(key=None, text=f"Invented q{i}", kind=rules.FREE_TEXT)
        for i in range(rules.MAX_QUESTIONS + 1)
    ]
    error = _refused([], many)
    assert (error.code, error.field) == ("too_many", "questions")
    options = tuple(Option(None, f"Invented o{i}") for i in range(rules.MAX_OPTIONS + 1))
    error = _refused([], [Question(key=None, text="Invented q", kind=rules.SINGLE_CHOICE, options=options)])
    assert (error.code, error.field) == ("too_many", "questions[0].options")
    assert rules.plan_save([], many[: rules.MAX_QUESTIONS], used=False).changed
    long = "x" * (rules.QUESTION_TEXT_MAX + 1)
    assert _refused([], [Question(key=None, text=long, kind=rules.FREE_TEXT)]).field == "questions[0].text"


def test_readiness_needs_an_active_option_on_every_active_choice_question():
    assert rules.ready(_current()) and rules.not_ready(_current()) == []
    bare = Question(key=21, text="Invented bare", kind=rules.MULTIPLE_CHOICE)
    off = Question(
        key=22, text="Invented off", kind=rules.SINGLE_CHOICE, options=(Option(1, "a", is_active=False),)
    )
    retired = Question(key=23, text="Invented retired", kind=rules.SINGLE_CHOICE, is_active=False)
    questions = [*_current(), bare, off, retired]
    assert rules.not_ready(questions) == [21, 22]
    assert rules.ready(questions) is False
    assert rules.ready([]) is True


def test_copy_for_next_keeps_keys_order_and_deactivated_rows():
    source = _current()
    source[1] = Question(
        key=12, text="Invented free question", kind=rules.FREE_TEXT, is_active=False, sort_order=2
    )
    source[0] = Question(
        key=11,
        text="Invented question about skin type",
        kind=rules.SINGLE_CHOICE,
        required=True,
        sort_order=1,
        options=(
            Option(101, "Invented dry", sort_order=1),
            Option(102, "Invented oily", is_active=False, sort_order=2),
        ),
    )
    copy = rules.copy_for_next(source)
    assert copy == tuple(source)
    assert copy[1].is_active is False and copy[0].options[1].is_active is False
    assert copy is not source
