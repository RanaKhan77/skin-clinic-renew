"""Request shapes of the assessments API (F-07-T2; tech spec #70 §Contracts, routes). Required values,
active masters, the questions and options of the template version and the caps are checked by the
service and ``rules.validate_answers``, so the message names the field. Free text (reception
observations, free-text answers) refuses control characters but line breaks with 422 naming the field,
without repeating the value (inv#21)."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.ids import MAX_ID, MIN_ID
from app.modules.assessments import rules
from app.modules.patients.schemas import LinesText

# A bound on a list in one request against oversized bodies, not a business value.
_LIST_BOUND = 500


def _id(default: Any = None) -> Any:
    """An id in the bigint range (F-04 Verify R5)."""
    return Field(default=default, ge=MIN_ID, le=MAX_ID)


def _ids() -> Any:
    return Field(default_factory=list, max_length=_LIST_BOUND)


class AnswerIn(BaseModel):
    """The answer to one question of the template version: ``text_value`` for free text, ``yes_no``
    for yes/no, ``option_ids`` for a choice question."""

    model_config = ConfigDict(extra="forbid")

    question_id: int | None = _id()
    text_value: LinesText | None = Field(default=None, max_length=rules.ANSWER_TEXT_MAX)
    yes_no: bool | None = None
    option_ids: list[int] = _ids()


class ContentIn(BaseModel):
    """The content of an assessment version: the fixed intake fields and the answers."""

    model_config = ConfigDict(extra="forbid")

    primary_concern_id: int | None = _id()
    secondary_concern_ids: list[int] = _ids()
    treatment_interest_ids: list[int] = _ids()
    area_ids: list[int] = _ids()
    observations: LinesText | None = Field(default=None, max_length=rules.OBSERVATIONS_MAX)
    answers: list[AnswerIn] = Field(default_factory=list, max_length=_LIST_BOUND)


class FillIn(ContentIn):
    """A new assessment on today's visit against the current reception-intake version, from the copy of
    the version's counter the form loaded. ``carried_from_id`` names the earlier assessment an Update
    was pre-filled from."""

    visit_id: int | None = _id()
    template_version_id: int | None = _id()
    template_version: int | None = None
    carried_from_id: int | None = _id()


class CarryForwardIn(BaseModel):
    """No change: the patient's latest assessment carried forward onto today's visit."""

    model_config = ConfigDict(extra="forbid")

    visit_id: int | None = _id()
    from_assessment_id: int | None = _id()


class UpdateIn(ContentIn):
    """A new version of a saved assessment, from the copy of its ``version`` (inv#11)."""

    version: int | None = None
