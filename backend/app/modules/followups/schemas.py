"""Request shapes of the follow-up API (F-16; decision 7910169204 on #106). Free text refuses control
characters with 422 naming the field, as the appointments and patients APIs do; required values and the
date rules are checked by the service, so the message names the field."""

import datetime as dt
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.ids import MAX_ID, MIN_ID
from app.modules.appointments.models import NOTE_LEN as APPOINTMENT_NOTE_LEN
from app.modules.followups.statuses import NOTE_LEN, PURPOSE_LEN, REASON_LEN
from app.modules.patients.schemas import LinesText, PlainText

Id = int | None


def _id() -> Any:
    return Field(default=None, ge=MIN_ID, le=MAX_ID)


class AddIn(BaseModel):
    """A follow-up added by hand (scope 1): the patient, the treatment journey (an Active one, needed
    while journeys are on at the branch), what it is for, the due date and an optional note."""

    model_config = ConfigDict(extra="forbid")

    patient_id: Id = _id()
    journey_id: Id = _id()
    purpose: PlainText | None = Field(default=None, max_length=PURPOSE_LEN)
    due_on: dt.date | None = None
    note: LinesText | None = Field(default=None, max_length=NOTE_LEN)


class BookIn(BaseModel):
    """Book from a follow-up (scope 2) through F-08's booking: the patient, the branch and the journey
    are the follow-up's; the rest is F-08's booking with every rule it has. ``version`` is the copy of
    the follow-up the screen loaded (inv#11)."""

    model_config = ConfigDict(extra="forbid")

    version: int | None = None
    doctor_id: Id = _id()
    appointment_type_id: Id = _id()
    date: dt.date | None = None
    start_time: dt.time | None = None
    source: PlainText | None = Field(default=None, max_length=20)
    note: LinesText | None = Field(default=None, max_length=APPOINTMENT_NOTE_LEN)
    overbook: bool = False


class ReasonIn(BaseModel):
    """Close or reopen with a reason (required; the service names it) from the copy of ``version``."""

    model_config = ConfigDict(extra="forbid")

    version: int | None = None
    reason: PlainText | None = Field(default=None, max_length=REASON_LEN)


class CallIn(BaseModel):
    """A call on one of the four lists: exactly one of a follow-up, a missed appointment or a journey
    with sessions not booked; an active outcome, an optional next call date and an optional note."""

    model_config = ConfigDict(extra="forbid")

    follow_up_id: Id = _id()
    appointment_id: Id = _id()
    journey_id: Id = _id()
    outcome_id: Id = _id()
    next_call_on: dt.date | None = None
    note: LinesText | None = Field(default=None, max_length=NOTE_LEN)
