"""Assessment rules without a database (F-07-T2; task #72; PRD #70 req. 4, 6, 7, 8; VR-014; BR-ASM-010;
tech spec #70 §Architecture, the assessment; §Testing T2; inv#9).

``validate_answers`` (required, kinds, a single choice has exactly one option, options of the question
only, active only), ``carry_answers`` (kept, dropped question, dropped option, kind change, new question
empty) and ``changed`` (which fixed fields and questions a version changed). Every value is invented.
"""

import pytest

from app.core.errors import AppError
from app.modules.assessments.rules import (
    ANSWER_TEXT_MAX,
    Answer,
    OptionDef,
    QuestionDef,
    Snapshot,
    carry_answers,
    changed,
    validate_answers,
)

SINGLE = QuestionDef(
    id=1,
    key=101,
    kind="single_choice",
    required=True,
    options=(OptionDef(11, 1011), OptionDef(12, 1012), OptionDef(13, 1013, is_active=False)),
)
MULTI = QuestionDef(id=2, key=102, kind="multiple_choice", options=(OptionDef(21, 1021), OptionDef(22, 1022)))
FREE = QuestionDef(id=3, key=103, kind="free_text")
YES_NO = QuestionDef(id=4, key=104, kind="yes_no", required=True)
OFF = QuestionDef(id=5, key=105, kind="free_text", required=True, is_active=False)
VERSION = (SINGLE, MULTI, FREE, YES_NO, OFF)


def good() -> list[Answer]:
    return [
        Answer(1, option_ids=(11,)),
        Answer(2, option_ids=(22, 21)),
        Answer(3, text_value="  Invented: none known  "),
        Answer(4, yes_no=False),
    ]


def refused(answers: list[Answer], code: str, field: str) -> AppError:
    with pytest.raises(AppError) as caught:
        validate_answers(VERSION, answers)
    assert caught.value.status_code == 422
    assert (caught.value.code, caught.value.field) == (code, field)
    return caught.value


# --- validate_answers ------------------------------------------------------------------------------


def test_a_complete_answer_set_is_returned_cleaned():
    cleaned = validate_answers(VERSION, good())
    by_question = {a.question_id: a for a in cleaned}
    assert by_question[1] == Answer(1, option_ids=(11,))
    assert by_question[2] == Answer(2, option_ids=(21, 22))
    assert by_question[3] == Answer(3, text_value="Invented: none known")
    assert by_question[4] == Answer(4, yes_no=False)


def test_empty_answers_to_optional_questions_are_dropped():
    answers = [Answer(1, option_ids=(12,)), Answer(2), Answer(3, text_value="   "), Answer(4, yes_no=True)]
    assert {a.question_id for a in validate_answers(VERSION, answers)} == {1, 4}


def test_a_required_question_must_be_answered():
    error = refused([a for a in good() if a.question_id != 4], "required", "answers")
    assert error.details == {"question_id": 4}


def test_an_empty_answer_to_a_required_question_names_its_place():
    answers = good()
    answers[0] = Answer(1)
    error = refused(answers, "required", "answers[0]")
    assert error.details == {"question_id": 1}


def test_a_required_question_that_is_inactive_is_not_asked():
    assert validate_answers(VERSION, good())  # OFF (required, inactive) needs no answer


def test_a_single_choice_takes_exactly_one_option():
    answers = good()
    answers[0] = Answer(1, option_ids=(11, 12))
    refused(answers, "invalid_value", "answers[0].option_ids")


def test_an_option_of_another_question_is_refused():
    answers = good()
    answers[1] = Answer(2, option_ids=(11,))
    refused(answers, "invalid_value", "answers[1].option_ids")


def test_an_inactive_option_is_refused_for_a_new_answer():
    answers = good()
    answers[0] = Answer(1, option_ids=(13,))
    refused(answers, "invalid_value", "answers[0].option_ids")


def test_a_question_of_another_version_is_refused():
    refused([*good(), Answer(99, text_value="Invented")], "invalid_value", "answers[4].question_id")


def test_an_inactive_question_cannot_be_answered():
    refused([*good(), Answer(5, text_value="Invented")], "invalid_value", "answers[4].question_id")


def test_a_question_answered_twice_is_refused():
    refused([*good(), Answer(3, text_value="Invented again")], "invalid_value", "answers[4].question_id")


@pytest.mark.parametrize(
    ("index", "answer", "field"),
    [
        (2, Answer(3, yes_no=True), "answers[2]"),
        (2, Answer(3, option_ids=(11,)), "answers[2]"),
        (3, Answer(4, text_value="Invented"), "answers[3]"),
        (3, Answer(4, option_ids=(11,)), "answers[3]"),
        (0, Answer(1, text_value="Invented"), "answers[0]"),
        (1, Answer(2, yes_no=True), "answers[1]"),
    ],
)
def test_an_answer_must_fit_the_kind_of_its_question(index, answer, field):
    answers = good()
    answers[index] = answer
    refused(answers, "invalid_value", field)


def test_a_free_text_answer_has_a_cap():
    answers = good()
    answers[2] = Answer(3, text_value="x" * (ANSWER_TEXT_MAX + 1))
    refused(answers, "invalid_value", "answers[2].text_value")


def test_a_refusal_never_repeats_the_typed_value():
    secret = "Invented secret Pellorin 3391"
    answers = good()
    answers[3] = Answer(4, text_value=secret)
    error = refused(answers, "invalid_value", "answers[3]")
    assert secret not in error.message and secret not in str(error.details)


# --- carry_answers ---------------------------------------------------------------------------------

# The next template version: same keys, new ids. MULTI lost option 1021; FREE became yes/no; YES_NO was
# deactivated; a new question 106 was added; SINGLE kept every option.
N_SINGLE = QuestionDef(
    id=31,
    key=101,
    kind="single_choice",
    required=True,
    options=(OptionDef(311, 1011), OptionDef(312, 1012), OptionDef(313, 1013, is_active=False)),
)
N_MULTI = QuestionDef(
    id=32,
    key=102,
    kind="multiple_choice",
    options=(OptionDef(321, 1021, is_active=False), OptionDef(322, 1022)),
)
N_FREE = QuestionDef(id=33, key=103, kind="yes_no")
N_YES_NO = QuestionDef(id=34, key=104, kind="yes_no", required=True, is_active=False)
N_NEW = QuestionDef(id=36, key=106, kind="free_text", required=True)
NEXT = (N_SINGLE, N_MULTI, N_FREE, N_YES_NO, N_NEW)


def test_carry_answers_keeps_answers_by_question_and_option_key():
    carried = {a.question_id: a for a in carry_answers(good(), VERSION, NEXT)}
    assert carried[31] == Answer(31, option_ids=(311,))


def test_carry_answers_drops_an_option_no_longer_active():
    carried = {a.question_id: a for a in carry_answers(good(), VERSION, NEXT)}
    assert carried[32] == Answer(32, option_ids=(322,))


def test_carry_answers_drops_a_choice_answer_left_with_no_option():
    old = [Answer(2, option_ids=(21,))]
    assert carry_answers(old, VERSION, NEXT) == ()


def test_carry_answers_drops_a_question_whose_kind_changed_or_that_is_no_longer_active():
    carried = {a.question_id for a in carry_answers(good(), VERSION, NEXT)}
    assert 33 not in carried  # free text became yes/no
    assert 34 not in carried  # deactivated


def test_carry_answers_leaves_a_new_question_empty():
    assert 36 not in {a.question_id for a in carry_answers(good(), VERSION, NEXT)}


def test_carry_answers_onto_the_same_version_copies_everything():
    cleaned = validate_answers(VERSION, good())
    assert set(carry_answers(cleaned, VERSION, VERSION)) == set(cleaned)


# --- changed ---------------------------------------------------------------------------------------


def snapshot(**over) -> Snapshot:
    values = {
        "primary_concern_id": 7,
        "secondary_concern_ids": frozenset({8}),
        "treatment_interest_ids": frozenset({9}),
        "area_ids": frozenset({10}),
        "observations": "Invented observation",
        "answers": tuple(validate_answers(VERSION, good())),
    }
    values.update(over)
    return Snapshot(**values)


def test_changed_names_nothing_for_an_identical_version():
    assert changed(snapshot(), snapshot()) == {"fields": [], "question_ids": []}


def test_changed_names_the_fixed_fields_and_questions_that_changed():
    answers = list(snapshot().answers)
    answers = [a for a in answers if a.question_id != 3]  # the free-text answer was cleared
    answers = [Answer(4, yes_no=True) if a.question_id == 4 else a for a in answers]
    cur = snapshot(
        primary_concern_id=70,
        area_ids=frozenset({10, 11}),
        observations="Invented observation, revised",
        answers=tuple(answers),
    )
    assert changed(snapshot(), cur) == {
        "fields": ["primary_concern_id", "area_ids", "observations"],
        "question_ids": [3, 4],
    }


def test_changed_for_the_first_version_names_what_it_holds():
    first = snapshot(secondary_concern_ids=frozenset(), observations=None)
    assert changed(None, first) == {
        "fields": ["primary_concern_id", "treatment_interest_ids", "area_ids"],
        "question_ids": [1, 2, 3, 4],
    }
