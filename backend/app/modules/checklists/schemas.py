"""Request shapes of the checklists API (F-07-T1; tech spec #70 §Contracts, routes). Required values,
kinds, keys and caps are checked by the service and ``rules.plan_save``, so the message names the field.
Free text refuses control characters with 422 naming the field, without repeating the value (inv#21)."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.ids import MAX_ID, MIN_ID
from app.modules.checklists import rules
from app.modules.patients.schemas import PlainText

# A bound on the body against oversized requests; the business caps (rules.MAX_QUESTIONS,
# rules.MAX_OPTIONS) answer 422 ``too_many`` from the rules, naming the list.
_LIST_BOUND = 1000


def _key() -> Any:
    """An optional key in the bigint range (F-04 Verify R5)."""
    return Field(default=None, ge=MIN_ID, le=MAX_ID)


class CreateIn(BaseModel):
    """A new template with an empty version 1."""

    model_config = ConfigDict(extra="forbid")

    name: PlainText | None = Field(default=None, max_length=rules.NAME_MAX)
    use: PlainText | None = Field(default=None, max_length=rules.USE_MAX)


class RenameIn(BaseModel):
    """Rename a template, from the copy of ``version`` (inv#11)."""

    model_config = ConfigDict(extra="forbid")

    name: PlainText | None = Field(default=None, max_length=rules.NAME_MAX)
    version: int | None = None


class OptionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    option_key: int | None = _key()
    label: PlainText = Field(default="", max_length=rules.OPTION_LABEL_MAX)
    is_active: bool = True


class QuestionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_key: int | None = _key()
    text: PlainText = Field(default="", max_length=rules.QUESTION_TEXT_MAX)
    kind: PlainText = Field(default="", max_length=rules.KIND_MAX)
    required: bool = False
    is_active: bool = True
    options: list[OptionIn] = Field(default_factory=list, max_length=_LIST_BOUND)


class SaveIn(BaseModel):
    """The whole current version, in order, from the copy of its ``version`` counter (inv#11). Every
    existing question and option must be listed; removal is ``is_active: false``."""

    model_config = ConfigDict(extra="forbid")

    version: int | None = None
    questions: list[QuestionIn] = Field(default_factory=list, max_length=_LIST_BOUND)
