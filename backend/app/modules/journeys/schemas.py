"""Request shapes of the journeys API (F-10-T1; tech spec #62 §Contracts, routes). Required values and the
date, doctor, treatment and plan rules are checked by the service, so the message names the field.
Free text refuses control characters (line breaks allowed) with 422 naming the field, without
repeating the value (inv#21)."""

from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.ids import MAX_ID, MIN_ID
from app.modules.journeys.rules import NOTE_MAX, REASON_MAX
from app.modules.patients.schemas import MAX_PAGE, MAX_SEARCH_LEN, LinesText, PlainText

Id = int | None


def _id() -> Any:
    """An optional id in the bigint range (F-04 Verify R5)."""
    return Field(default=None, ge=MIN_ID, le=MAX_ID)


class StartIn(BaseModel):
    """Start a journey for a patient at the active branch (PRD #62 req. 6). The treatment is required
    while ``journeys.require_treatment`` is on; ``planned_sessions`` may be empty."""

    model_config = ConfigDict(extra="forbid")

    patient_id: Id = _id()
    treatment_category_id: Id = _id()
    treatment_id: Id = _id()
    doctor_id: Id = _id()
    start_date: date | None = None
    planned_sessions: int | None = Field(default=None, ge=MIN_ID, le=MAX_ID)


class EditIn(BaseModel):
    """Change the doctor, the start date and the planned sessions of an open journey, or fill an empty
    treatment (PRD #62 req. 20). Only the fields sent change; there is no category field."""

    model_config = ConfigDict(extra="forbid")

    doctor_id: Id = _id()
    start_date: date | None = None
    planned_sessions: int | None = Field(default=None, ge=MIN_ID, le=MAX_ID)
    treatment_id: Id = _id()
    version: int | None = None


class VersionIn(BaseModel):
    """Put on hold or resume, from the copy of ``version`` (inv#11)."""

    model_config = ConfigDict(extra="forbid")

    version: int | None = None


class CloseIn(BaseModel):
    """Complete or discontinue with outcome notes (VR-036; the service names a missing one)."""

    model_config = ConfigDict(extra="forbid")

    notes: LinesText | None = Field(default=None, max_length=NOTE_MAX)
    version: int | None = None


class ReopenIn(BaseModel):
    """Reopen a closed journey with a reason (PRD #62 req. 3a)."""

    model_config = ConfigDict(extra="forbid")

    reason: LinesText | None = Field(default=None, max_length=REASON_MAX)
    version: int | None = None


class NoteIn(BaseModel):
    """A note on an open journey (PRD #62 req. 5); append-only."""

    model_config = ConfigDict(extra="forbid")

    text: LinesText | None = Field(default=None, max_length=NOTE_MAX)


class RecordSessionIn(BaseModel):
    """A completed session recorded without an appointment (PRD #62 req. 7): its date, not after today
    on the branch clock (the service names a missing or future one)."""

    model_config = ConfigDict(extra="forbid")

    session_date: date | None = None


class UndoSessionIn(BaseModel):
    """Undo a session completion with a reason (PRD #62 req. 7), from the copy of ``version``."""

    model_config = ConfigDict(extra="forbid")

    reason: LinesText | None = Field(default=None, max_length=REASON_MAX)
    version: int | None = None


class SearchIn(BaseModel):
    """The Treatments list (PRD #62 req. 13): status (default Active), category, doctor, the patient
    search text (a name, number or mobile; sent in the body, never in a URL) and the page."""

    model_config = ConfigDict(extra="forbid")

    status: str | None = Field(default=None, max_length=20)
    treatment_category_id: Id = _id()
    doctor_id: Id = _id()
    q: PlainText = Field(default="", max_length=MAX_SEARCH_LEN)
    page: int = Field(default=1, ge=1, le=MAX_PAGE)
