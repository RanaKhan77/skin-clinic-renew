"""Request shapes of the patients API (F-06-T1, F-06-T2, F-06-T3). Search and duplicate-check text travel in
these bodies, never in a URL (tech spec #44 §Security). Every free-text field refuses control
characters with 422 naming the field, without repeating the value (review #45 F1)."""

import unicodedata
from datetime import date
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.core.ids import MAX_ID, MIN_ID
from app.models.base import NAME_LEN
from app.modules.patients.models import REASON_LEN, TITLE_LEN
from app.modules.patients.rules import MAX_AGE

# Technical guards on the size of one request, not business values.
MAX_SEARCH_LEN = 100
MAX_PHONE_LEN = 30
MAX_PAGE = 100_000


def _no_control_characters(value: str | None) -> str | None:
    """Refuse NUL and the other control characters before any query runs (review #45 F1): the
    database refuses NUL, and the message never repeats the value."""
    if value is not None and any(unicodedata.category(ch) == "Cc" for ch in value):
        raise ValueError("Remove the control characters from this field.")
    return value


PlainText = Annotated[str, AfterValidator(_no_control_characters)]


class SearchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    q: PlainText = Field(default="", max_length=MAX_SEARCH_LEN)
    filter: Literal["all", "new_30_days", "closed"] = "all"
    page: int = Field(default=1, ge=1, le=MAX_PAGE)


class DuplicatesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mobile: PlainText | None = Field(default=None, max_length=MAX_PHONE_LEN)
    full_name: PlainText | None = Field(default=None, max_length=NAME_LEN)
    date_of_birth: date | None = None
    age: int | None = Field(default=None, ge=0, le=MAX_AGE)
    exclude_patient_id: int | None = None


# --- Registration, edit, visits and the charges preview (F-06-T2) ---------------------------------

# Technical guard on one free-text field, not a business value.
MAX_TEXT_LEN = 2000
_LINE_BREAKS = frozenset("\n\r\t")


def _no_control_characters_but_lines(value: str | None) -> str | None:
    """As ``PlainText``, but line breaks and tabs are allowed (address, comments)."""
    if value is not None and any(unicodedata.category(ch) == "Cc" and ch not in _LINE_BREAKS for ch in value):
        raise ValueError("Remove the control characters from this field.")
    return value


LinesText = Annotated[str, AfterValidator(_no_control_characters_but_lines)]


class VisitIn(BaseModel):
    """The visit to open: the doctor (required, checked by the service so the message names it),
    the department (default: the doctor's at the branch) and the visit type (default: the locked
    value ``consultation``)."""

    model_config = ConfigDict(extra="forbid")

    doctor_id: int | None = None
    department_id: int | None = None
    appointment_type_id: int | None = None


class PatientFields(BaseModel):
    """The patient's details. Required fields are checked by the service, which names the first one
    missing ("Gender is required"; REQ-REG-008)."""

    model_config = ConfigDict(extra="forbid")

    title: PlainText | None = Field(default=None, max_length=TITLE_LEN)
    full_name: PlainText | None = Field(default=None, max_length=NAME_LEN)
    mobile: PlainText | None = Field(default=None, max_length=MAX_PHONE_LEN)
    alternate_phone: PlainText | None = Field(default=None, max_length=MAX_PHONE_LEN)
    date_of_birth: date | None = None
    age: int | None = Field(default=None, ge=0, le=MAX_AGE)
    gender_id: int | None = None
    email: PlainText | None = Field(default=None, max_length=NAME_LEN)
    address: LinesText | None = Field(default=None, max_length=MAX_TEXT_LEN)
    country_id: int | None = None
    notes: LinesText | None = Field(default=None, max_length=MAX_TEXT_LEN)
    enquiry_source_id: int | None = None
    referral_agent_id: int | None = None
    referred_by: PlainText | None = Field(default=None, max_length=NAME_LEN)
    # Save although possible duplicates were listed (AC-REG-01): the user confirmed a new patient.
    confirm_new: bool = False


class RegisterIn(PatientFields):
    visit: VisitIn = Field(default_factory=VisitIn)


class PatientEditIn(PatientFields):
    """Only the fields sent are changed; ``version`` is the copy the screen loaded (inv#11)."""

    version: int | None = None


class ChargesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doctor_id: int | None = None
    patient_id: int | None = None


# --- Closing a duplicate and reopening it (F-06-T3; REQ-REG-009) ----------------------------------


class CloseIn(BaseModel):
    """Close the patient into ``kept_patient_id``. The kept patient and the reason are required and
    checked by the service, so the message names the field; ``version`` is the copy loaded."""

    model_config = ConfigDict(extra="forbid")

    kept_patient_id: int | None = Field(default=None, ge=MIN_ID, le=MAX_ID)
    reason: PlainText | None = Field(default=None, max_length=REASON_LEN)
    version: int | None = None


class ReopenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int | None = None
