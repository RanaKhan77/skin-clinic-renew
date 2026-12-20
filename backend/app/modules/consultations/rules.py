"""Consultation rules without a database (F-09-T1; Master PRD F-09-T01, F-09-T02; PRD #78 req. 1, 5, 9, 10;
REQ-CON-004, REQ-CON-010, BR-CON-016, BR-CON-018, VR-026, VR-030; tech spec #78 §Architecture, module
layout; inv#9). One authority each, unit-tested directly (tests/test_consultation_rules.py):

- the statuses of a consultation, its origins, the notes fields, the follow-up kinds and the caps;
- ``queue_status`` and ``queue_order``: the doctor queue's status of a visit and its order;
- ``check_tags``: every item names a journey of the consultation; with journeys on every item is
  tagged; ``unlink_blocked``: a journey with items cannot be unlinked;
- ``follow_up_due``: an interval converted to a date from the consultation's (branch) date;
- ``plan_items``: a whole-draft save as keep, change, add and deactivate (nothing is deleted, inv#5);
- ``amend_check``: an item acted on downstream (F-12, F-15) is never removed and its identity fields
  never change; only its free-text fields may (Product Owner, Open architecture decision 14);
- ``linkable``: a journey a consultation may link (the patient's, at the consultation's branch,
  Active; Product Owner, Open architecture decision 6);
- ``submit_problems``: what a submit needs (a journey where journeys are on, the follow-up decision,
  the required vitals).
"""

import calendar
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Protocol

from app.modules.journeys import rules as journey_rules

# --- Statuses, origins and kinds --------------------------------------------------------------------

DRAFT = "draft"
SUBMITTED = "submitted"
REOPENED = "reopened"
STATUSES = (DRAFT, SUBMITTED, REOPENED)
EDITABLE = (DRAFT, REOPENED)

CLINIC = "clinic"
MIGRATION = "migration"
ORIGINS = (CLINIC, MIGRATION)

# The doctor queue's statuses (PRD #78 req. 1).
WAITING = "waiting"
IN_CONSULTATION = "in_consultation"
DONE = "done"
QUEUE_STATUSES = (WAITING, IN_CONSULTATION, DONE)

# The three notes fields with versions (Open architecture decision 11) and where a version came from.
COMPLAINTS = "complaints"
FINDINGS = "findings"
TREATMENT_ADVISED = "treatment_advised"
NOTE_FIELDS = (COMPLAINTS, FINDINGS, TREATMENT_ADVISED)
TYPED = "typed"
SPEECH = "speech"
MIGRATED = "migrated"
NOTE_SOURCES = (TYPED, SPEECH, MIGRATED)

FOLLOW_UP_DATE = "date"
FOLLOW_UP_INTERVAL = "interval"
FOLLOW_UP_NOT_REQUIRED = "not_required"
FOLLOW_UP_KINDS = (FOLLOW_UP_DATE, FOLLOW_UP_INTERVAL, FOLLOW_UP_NOT_REQUIRED)
DAYS = "days"
WEEKS = "weeks"
MONTHS = "months"
INTERVAL_UNITS = (DAYS, WEEKS, MONTHS)

# The item kinds of a consultation that carry a journey (D-33; vitals carry none).
DIAGNOSIS = "diagnosis"
PROCEDURE = "procedure"
PRESCRIPTION_LINE = "prescription_line"
INVESTIGATION = "investigation"
FOLLOW_UP = "follow_up"
TAGGED_KINDS = (DIAGNOSIS, PROCEDURE, PRESCRIPTION_LINE, INVESTIGATION, FOLLOW_UP)

# What an amend may not change on an item acted on downstream (Open architecture decision 14): the
# fields F-12 and F-15 act on. Every other field of such an item is free text and may be edited.
PROCEDURE_IDENTITY = ("procedure_master_id", "journey_id", "planned_sessions", "planned_on", "planned_time")
PRESCRIPTION_LINE_IDENTITY = ("medicine_id", "journey_id", "unit_id", "days")

# --- Technical caps (against typing errors and oversized requests, not business limits) -------------

STATUS_LEN = 20
TEXT_MAX = 500  # billing comment, allergies, a diagnosis text, instructions, remarks, a reopen reason
PRESCRIPTION_TEXT_MAX = 2000
DOSAGE_MAX = 100
VITAL_TEXT_MAX = 60
NOTE_MAX = 4000
DAYS_MAX = 999
INTERVAL_MAX = 999
PLANNED_MAX = journey_rules.PLANNED_MAX
REASON_MAX = journey_rules.REASON_MAX
ITEMS_MAX = 50  # items of one kind in one consultation (422 too_many)
ACTED_ON_KIND_LEN = 20


@dataclass(frozen=True)
class Problem:
    """A refusal a rule found: a stable code, the field it names and, for an item, its kind and key."""

    code: str
    field: str | None = None
    kind: str | None = None
    item: Any = None


# --- The doctor queue (PRD #78 req. 1) ----------------------------------------------------------------


def queue_status(status: str | None) -> str:
    """The queue status of a visit from its consultation's status (none yet: waiting)."""
    if status is None:
        return WAITING
    if status in EDITABLE:
        return IN_CONSULTATION
    if status == SUBMITTED:
        return DONE
    raise ValueError(f"unknown consultation status {status!r}")


class QueueRow(Protocol):
    @property
    def visited_at(self) -> datetime: ...

    @property
    def visit_id(self) -> int: ...


def queue_order[R: QueueRow](rows: Iterable[R]) -> list[R]:
    """Arrival order: by the visit's time, then by the visit's id (two visits at one moment)."""
    return sorted(rows, key=lambda r: (r.visited_at, r.visit_id))


# --- Journey tagging (REQ-CON-010, D-33, VR-026) -------------------------------------------------------


@dataclass(frozen=True)
class Tagged:
    """An item of a consultation as the tagging rule sees it: its kind, a key the refusal names (an id
    or a position) and its journey."""

    kind: str
    key: Any
    journey_id: int | None


def check_tags(journey_ids: set[int], items: Iterable[Tagged], journeys_on: bool) -> list[Problem]:
    """Every tagged item names one of the consultation's active journey links; with journeys on at the
    branch every item is tagged. With journeys off an item may carry no journey (Open architecture
    decision 7); a tag it still carries must name a link."""
    problems: list[Problem] = []
    for item in items:
        if item.journey_id is None:
            if journeys_on:
                problems.append(Problem("journey_required", "journey_id", item.kind, item.key))
        elif item.journey_id not in journey_ids:
            problems.append(Problem("invalid_value", "journey_id", item.kind, item.key))
    return problems


def unlink_blocked(journey_id: int, items: Iterable[Tagged]) -> bool:
    """A journey link cannot be removed while an active item is tagged to it."""
    return any(item.journey_id == journey_id for item in items)


# --- Follow-up (VR-030) -------------------------------------------------------------------------------


def follow_up_due(consulted_on: date, count: int, unit: str) -> date:
    """The date an interval falls on, counted from the consultation's date (the branch's calendar):
    days, weeks, or calendar months with the day clamped to the month's end (31 Jan + 1 month is the
    last day of February)."""
    if not 1 <= count <= INTERVAL_MAX:
        raise ValueError(f"interval count {count} out of range")
    if unit == DAYS:
        return consulted_on + timedelta(days=count)
    if unit == WEEKS:
        return consulted_on + timedelta(weeks=count)
    if unit == MONTHS:
        months = consulted_on.month - 1 + count
        year, month = consulted_on.year + months // 12, months % 12 + 1
        day = min(consulted_on.day, calendar.monthrange(year, month)[1])
        return date(year, month, day)
    raise ValueError(f"unknown interval unit {unit!r}")


# --- The whole-draft save (inv#5) --------------------------------------------------------------------


@dataclass
class Plan:
    """What a save does to one kind of item: ``keep`` and ``deactivate`` are ids, ``change`` maps an id to
    the fields that differ (name -> new value), ``add`` holds the new items in their order."""

    keep: list[int] = field(default_factory=list)
    change: dict[int, dict[str, Any]] = field(default_factory=dict)
    add: list[Mapping[str, Any]] = field(default_factory=list)
    deactivate: list[int] = field(default_factory=list)


def plan_items(
    current: Mapping[int, Mapping[str, Any]], payload: Sequence[Mapping[str, Any]], *, kind: str = ""
) -> tuple[Plan, list[Problem]]:
    """Compare the active items (id -> field values) with a save's items. An item with an ``id`` changes in
    place (only the fields it sends); one without is added; an active item missing from the payload is
    deactivated, never deleted. An unknown or repeated id is a problem naming the item's position."""
    plan, problems, seen = Plan(), [], set()
    for position, item in enumerate(payload):
        item_id = item.get("id")
        if item_id is None:
            plan.add.append(item)
            continue
        if item_id not in current or item_id in seen:
            problems.append(Problem("invalid_value", "id", kind, position))
            continue
        seen.add(item_id)
        changed = {
            name: value
            for name, value in item.items()
            if name != "id" and current[item_id].get(name) != value
        }
        if changed:
            plan.change[item_id] = changed
        else:
            plan.keep.append(item_id)
    plan.deactivate = [item_id for item_id in current if item_id not in seen]
    return plan, problems


def amend_check(plan: Plan, acted_on: set[int], identity: Sequence[str], *, kind: str = "") -> list[Problem]:
    """An item acted on downstream is never deactivated and its identity fields never change; its free-text
    fields may (Open architecture decision 14). New items may always be added."""
    problems: list[Problem] = []
    for item_id in plan.deactivate:
        if item_id in acted_on:
            problems.append(Problem("item_acted_on", None, kind, item_id))
    for item_id, changed in plan.change.items():
        if item_id in acted_on:
            for name in identity:
                if name in changed:
                    problems.append(Problem("item_acted_on", name, kind, item_id))
    return problems


# --- Linking a journey (Open architecture decision 6) ------------------------------------------------


class JourneyLike(Protocol):
    @property
    def patient_id(self) -> int: ...

    @property
    def branch_id(self) -> int: ...

    @property
    def status(self) -> str: ...

    @property
    def is_active(self) -> bool: ...


def linkable(journey: JourneyLike | None, patient_id: int, branch_id: int) -> str | None:
    """None when the consultation may link ``journey``; ``not_found`` for none, another patient's or
    another branch's (answered 404); ``journey_not_active`` for an On hold, Completed or Discontinued
    one. The treating doctor does not matter (decision 6)."""
    if journey is None or not journey.is_active:
        return "not_found"
    if journey.patient_id != patient_id or journey.branch_id != branch_id:
        return "not_found"
    if journey.status != journey_rules.ACTIVE:
        return "journey_not_active"
    return None


# --- Submit (BR-CON-018, AC-CON-02, VR-024, VR-030) --------------------------------------------------


@dataclass(frozen=True)
class SubmitDraft:
    """What a submit checks: the number of active journey links, the follow-up decision (its kind, or
    none) and the clinical fields filled."""

    journey_count: int
    follow_up_kind: str | None
    filled_fields: frozenset[int] = frozenset()


def submit_problems(
    draft: SubmitDraft, journeys_on: bool, required_fields: Mapping[int, str]
) -> list[Problem]:
    """A consultation is submitted with at least one journey where journeys are on (AC-CON-02), with the
    follow-up decided (a date, an interval or not required) and every required clinical field filled
    (``required_fields``: id -> label)."""
    problems: list[Problem] = []
    if journeys_on and draft.journey_count < 1:
        problems.append(Problem("journey_required", "journeys"))
    if draft.follow_up_kind not in FOLLOW_UP_KINDS:
        problems.append(Problem("follow_up_required", "follow_up"))
    for field_id in sorted(required_fields):
        if field_id not in draft.filled_fields:
            problems.append(Problem("required", f"vitals.{field_id}", "vital", field_id))
    return problems
