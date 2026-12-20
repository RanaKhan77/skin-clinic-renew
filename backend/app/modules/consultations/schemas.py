"""Request shapes of the consultations API (F-09-T1; tech spec #78 §Contracts, routes). Required values and
the visit, journey and keyword rules are checked by the service, so the message names the field. Free
text refuses control characters with 422 naming the field, without repeating the value (inv#21). Every
shape forbids unknown fields."""

from datetime import date, time
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.ids import MAX_ID, MIN_ID
from app.models.base import NAME_LEN
from app.modules.consultations import rules
from app.modules.patients.schemas import LinesText, PlainText

Id = int | None


def _id() -> Any:
    """An optional id in the bigint range (F-04 Verify R5)."""
    return Field(default=None, ge=MIN_ID, le=MAX_ID)


class StartIn(BaseModel):
    """Start (or return) the consultation of today's visit (PRD #78 req. 3)."""

    model_config = ConfigDict(extra="forbid")

    visit_id: Id = _id()


class VersionIn(BaseModel):
    """A change to the consultation from the copy of ``version`` (inv#11)."""

    model_config = ConfigDict(extra="forbid")

    version: int | None = None


class ReopenIn(VersionIn):
    """Reopen a submitted consultation with a reason (BR-CON-018), from the copy of ``version``."""

    reason: LinesText | None = Field(default=None, max_length=rules.REASON_MAX)


class LinkIn(VersionIn):
    """Link one of the patient's Active journeys at the consultation's branch (decision 6)."""

    journey_id: Id = _id()


class StartJourneyIn(VersionIn):
    """Start a journey from the consultation: F-10's start body without the patient, which is the
    consultation's; the doctor defaults to the consultation's doctor."""

    treatment_category_id: Id = _id()
    treatment_id: Id = _id()
    doctor_id: Id = _id()
    start_date: date | None = None
    planned_sessions: int | None = Field(default=None, ge=MIN_ID, le=MAX_ID)


class KeywordIn(BaseModel):
    """A diagnosis keyword typed on the consultation (AC-CON-04)."""

    model_config = ConfigDict(extra="forbid")

    name: PlainText | None = Field(default=None, max_length=NAME_LEN)


# --- The whole-draft save (F-09-T2; PRD #78 req. 4 to 9; VR-023 to VR-031) ---------------------------

# A technical bound on a list in one request; the business cap per kind (``rules.ITEMS_MAX``) is the
# service's, answered 422 ``too_many`` naming the list.
_LIST_BOUND = 500
SEARCH_MAX = 60


class _Item(BaseModel):
    model_config = ConfigDict(extra="forbid")


class VitalIn(_Item):
    """A clinical field's value: a number for a number field, a short text for a text field (VR-024)."""

    clinical_field_id: Id = _id()
    value_number: Decimal | None = Field(default=None, max_digits=12, decimal_places=3, allow_inf_nan=False)
    value_text: PlainText | None = Field(default=None, max_length=rules.VITAL_TEXT_MAX)


class _Tagged(_Item):
    """An item of the consultation: its id when it exists (absent: a new item) and its journey (D-33)."""

    id: Id = _id()
    journey_id: Id = _id()


class DiagnosisIn(_Tagged):
    """A keyword of the master with an optional qualifier, or free text alone (VR-025, D-09)."""

    diagnosis_keyword_id: Id = _id()
    text: PlainText | None = Field(default=None, max_length=rules.TEXT_MAX)


class ProcedureIn(_Tagged):
    """A procedure recommendation (VR-027); the planned sessions default to the procedure's."""

    procedure_master_id: Id = _id()
    instructions: LinesText | None = Field(default=None, max_length=rules.TEXT_MAX)
    planned_sessions: int | None = Field(default=None, ge=1, le=rules.PLANNED_MAX)
    planned_on: date | None = None
    planned_time: time | None = None


class LineIn(_Tagged):
    """A prescription line (VR-028); unit, dosage and days default to the medicine's."""

    medicine_id: Id = _id()
    unit_id: Id = _id()
    dosage: PlainText | None = Field(default=None, max_length=rules.DOSAGE_MAX)
    days: int | None = Field(default=None, ge=1, le=rules.DAYS_MAX)
    remarks: LinesText | None = Field(default=None, max_length=rules.TEXT_MAX)


class PrescriptionIn(_Item):
    """The prescription text and its lines (REQ-CON-006)."""

    text: LinesText | None = Field(default=None, max_length=rules.PRESCRIPTION_TEXT_MAX)
    lines: list[LineIn] = Field(default_factory=list, max_length=_LIST_BOUND)


class InvestigationIn(_Tagged):
    """An investigation advised (VR-029)."""

    investigation_id: Id = _id()
    remarks: LinesText | None = Field(default=None, max_length=rules.TEXT_MAX)


class FollowUpIn(_Item):
    """The follow-up decision (VR-030): a date, an interval converted to a date on the branch's calendar,
    or not required; a date or an interval is tagged to one journey."""

    kind: str | None = Field(default=None, max_length=rules.STATUS_LEN)
    due_on: date | None = None
    interval_count: int | None = Field(default=None, ge=1, le=rules.INTERVAL_MAX)
    interval_unit: str | None = Field(default=None, max_length=10)
    journey_id: Id = _id()


class SaveIn(VersionIn):
    """The whole editable content of a consultation from the copy of its ``version`` (the F-07 one-save
    pattern). An item sent with its ``id`` changes in place, one without is added, an active item left
    out is deactivated (never deleted)."""

    vitals: list[VitalIn] = Field(default_factory=list, max_length=_LIST_BOUND)
    diagnoses: list[DiagnosisIn] = Field(default_factory=list, max_length=_LIST_BOUND)
    procedures: list[ProcedureIn] = Field(default_factory=list, max_length=_LIST_BOUND)
    prescription: PrescriptionIn | None = None
    investigations: list[InvestigationIn] = Field(default_factory=list, max_length=_LIST_BOUND)
    follow_up: FollowUpIn | None = None
    billing_comment: LinesText | None = Field(default=None, max_length=rules.TEXT_MAX)
    allergies: LinesText | None = Field(default=None, max_length=rules.TEXT_MAX)


class MedicineSearchIn(BaseModel):
    """The medicine search of the prescription form; the text travels in the body, never in a URL."""

    model_config = ConfigDict(extra="forbid")

    q: PlainText = Field(default="", max_length=SEARCH_MAX)
