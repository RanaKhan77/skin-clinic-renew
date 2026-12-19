"""Request shapes of the appointments API (F-08-T1: holidays and leave; F-08-T2: booking, reschedule,
cancel and arrival). Free text refuses control characters with 422 naming the field, as the patients
API does (review #45 F1). Required values and the date and time rules are checked by the service, so
the message names the field."""

import datetime as dt
from datetime import date, time
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.ids import MAX_ID, MIN_ID
from app.models.base import NAME_LEN
from app.modules.appointments.models import NOTE_LEN, REASON_LEN
from app.modules.patients.schemas import LinesText, PatientFields, PlainText

Id = int | None


def _id() -> Any:
    """An optional id in the bigint range (F-04 Verify R5)."""
    return Field(default=None, ge=MIN_ID, le=MAX_ID)


class AppointmentIn(BaseModel):
    """A booking (PRD #55 req. 5, 11, 13, 17): ``patient_id`` or ``new_patient`` (F-06's patient
    fields with ``confirm_new``), exactly one. ``branch_id`` defaults to the active branch and
    ``appointment_type_id`` to the locked value Consultation. ``overbook`` books an extra patient
    into a taken slot where allowed; ``arrive`` books and marks arrival at once (a walk-in, today
    only). The source is one of the fixed list; the service names a missing or unknown one."""

    model_config = ConfigDict(extra="forbid")

    branch_id: Id = _id()
    patient_id: Id = _id()
    new_patient: PatientFields | None = None
    doctor_id: Id = _id()
    appointment_type_id: Id = _id()
    date: dt.date | None = None
    start_time: dt.time | None = None
    source: PlainText | None = Field(default=None, max_length=20)
    note: LinesText | None = Field(default=None, max_length=NOTE_LEN)
    overbook: bool = False
    arrive: bool = False
    # Rebook (F-08-T3): the missed appointment this booking replaces; its patient by default.
    rebooked_from_id: Id = _id()
    # F-10 (AC-APT-03): the patient's Active treatment journey; required for a needs-journey type
    # while journeys are switched on at the branch (``journeys.link.check_link``).
    journey_id: Id = _id()


class RescheduleIn(BaseModel):
    """Move a Scheduled appointment to another free slot (default: the same doctor), from the copy
    of ``version`` (inv#11), with an optional reason and, for an unlinked appointment of a needs-journey
    type, the journey to link."""

    model_config = ConfigDict(extra="forbid")

    date: dt.date | None = None
    start_time: dt.time | None = None
    doctor_id: Id = _id()
    reason: PlainText | None = Field(default=None, max_length=REASON_LEN)
    overbook: bool = False
    version: int | None = None
    # F-10: the journey of an appointment saved before F-10 whose type needs one; a linked
    # appointment keeps its link (``journeys.link.check_link``).
    journey_id: Id = _id()


class CancelIn(BaseModel):
    """Cancel a Scheduled appointment; the reason is required (the service names it)."""

    model_config = ConfigDict(extra="forbid")

    reason: PlainText | None = Field(default=None, max_length=REASON_LEN)
    version: int | None = None


class CloseMissedIn(BaseModel):
    """Close a missed appointment without rebooking; the reason is required (the service names it)."""

    model_config = ConfigDict(extra="forbid")

    reason: PlainText | None = Field(default=None, max_length=REASON_LEN)
    version: int | None = None


class ArriveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int | None = None


class HolidayIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    holiday_date: date | None = None
    name: PlainText | None = Field(default=None, max_length=NAME_LEN)


class HolidayEditIn(HolidayIn):
    """Only the fields sent change; ``version`` is the copy the screen loaded (inv#11)."""

    version: int | None = None


class LeaveIn(BaseModel):
    """Whole days from ``date_from`` to ``date_to`` (default: the one day), or, with both times,
    part of one day."""

    model_config = ConfigDict(extra="forbid")

    doctor_id: int | None = Field(default=None, ge=MIN_ID, le=MAX_ID)
    date_from: date | None = None
    date_to: date | None = None
    from_time: time | None = None
    to_time: time | None = None
    reason: PlainText | None = Field(default=None, max_length=REASON_LEN)


class LeaveEditIn(LeaveIn):
    version: int | None = None


class VersionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int | None = None
