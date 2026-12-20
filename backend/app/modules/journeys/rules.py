"""Journey rules without a database (F-10-T1; PRD #62 req. 2, 3, 3a, 6, 21; tech spec #62 §Architecture,
statuses and moves; inv#9). One authority each, unit-tested directly (tests/test_journey_rules.py):

- the four statuses, their labels and their display order;
- ``MOVES``: the allowed status moves, the permission each needs, the event it writes and the text it
  requires (outcome notes to close, a reason to reopen). Completed and Discontinued reach Active only
  by reopen; any other move is refused;
- the start-date bound (``journeys.max_future_start_days`` days after the branch's today at most; no
  lower bound), the treatment-required rule (``journeys.require_treatment``) and the planned-sessions
  bound (empty, or 1 to ``PLANNED_MAX``, a technical cap against typing errors);
- (F-10-T3; PRD #62 req. 7, 8, 22; REQ-TRT-004; BR-TRT-025) ``SESSION_MOVES``: the session moves, the
  permission and the journey statuses each needs; ``progress``: completed sessions only, attended
  ones awaiting completion, last and next visit; ``number_sessions``: completed sessions numbered by
  date, completion time and id, computed on read so an undo closes the numbering up.
"""

from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta

from app.modules.appointments import statuses as appointment_status

ACTIVE = "active"
ON_HOLD = "on_hold"
COMPLETED = "completed"
DISCONTINUED = "discontinued"
STATUSES = (ACTIVE, ON_HOLD, COMPLETED, DISCONTINUED)  # also the display order
OPEN = (ACTIVE, ON_HOLD)
CLOSED = (COMPLETED, DISCONTINUED)
STATUS_LABELS: dict[str, str] = {
    ACTIVE: "Active",
    ON_HOLD: "On hold",
    COMPLETED: "Completed",
    DISCONTINUED: "Discontinued",
}

# Where a journey was started: from the patient (F-10) or from the consultation (F-09).
PATIENT = "patient"
CONSULTATION = "consultation"
ORIGINS = (PATIENT, CONSULTATION)

NOTE = "note"
OUTCOME = "outcome"
REOPEN = "reopen"
SESSION_UNDO = "session_undo"
NOTE_KINDS = (NOTE, OUTCOME, REOPEN, SESSION_UNDO)
EVENT_KINDS = (
    "started", "edited", "held", "resumed", "completed", "discontinued", "reopened", "note_added",
    "session_attended", "session_completed", "session_undone",
)  # fmt: skip
ATTENDED = "attended"
SESSION_COMPLETED = "completed"
UNDONE = "undone"
SESSION_STATUSES = (ATTENDED, SESSION_COMPLETED, UNDONE)
FROM_APPOINTMENT = "appointment"
MANUAL = "manual"
SESSION_SOURCES = (FROM_APPOINTMENT, MANUAL)

PLANNED_MAX = 999  # a technical cap against typing errors, not a business limit
NOTE_MAX = 2000  # a note and outcome notes
REASON_MAX = 500  # a reopen or undo reason


@dataclass(frozen=True)
class Move:
    """One status action: the statuses it starts from, the status it reaches, the permission it
    needs, the event it writes and the request field that must carry text (or none)."""

    action: str
    sources: tuple[str, ...]
    to: str
    permission: str
    event: str
    text_field: str | None


MOVES: dict[str, Move] = {
    m.action: m
    for m in (
        Move("hold", (ACTIVE,), ON_HOLD, "journeys.edit", "held", None),
        Move("resume", (ON_HOLD,), ACTIVE, "journeys.edit", "resumed", None),
        Move("complete", OPEN, COMPLETED, "journeys.close", "completed", "notes"),
        Move("discontinue", OPEN, DISCONTINUED, "journeys.cancel", "discontinued", "notes"),
        Move("reopen", CLOSED, ACTIVE, "journeys.reopen", "reopened", "reason"),
    )
}


def move_for(status: str, action: str) -> Move | None:
    """The move ``action`` makes from ``status``, or None when it is not allowed."""
    move = MOVES.get(action)
    return move if move is not None and status in move.sources else None


def moves_between(from_status: str, to_status: str) -> tuple[Move, ...]:
    """Every action that moves a journey from ``from_status`` to ``to_status``."""
    return tuple(m for m in MOVES.values() if from_status in m.sources and m.to == to_status)


def status_rank(status: str) -> int:
    """Display order: Active, On hold, Completed, Discontinued (cards and lists)."""
    return STATUSES.index(status) if status in STATUSES else len(STATUSES)


def editable(status: str) -> bool:
    """Only an Active or On hold journey is edited or takes a note."""
    return status in OPEN


def start_date_ok(start: date, today: date, max_days: int) -> bool:
    """A start date may be in the past without a bound, and at most ``max_days`` after ``today``."""
    return start <= today + timedelta(days=max_days)


def treatment_required(setting_on: bool, treatment_id: int | None) -> bool:
    """True when the treatment is missing while ``journeys.require_treatment`` is on."""
    return setting_on and treatment_id is None


def planned_sessions_ok(value: int | None) -> bool:
    return value is None or 1 <= value <= PLANNED_MAX


# --- Sessions (F-10-T3; PRD #62 req. 7, 8, 22; tech spec #62 §Architecture, sessions) -------------


@dataclass(frozen=True)
class SessionMove:
    """One session action: the session statuses it starts from (``None``: a new session), the status
    it reaches for a session with an appointment and for one without (``None``: not possible), the
    permission it needs (``None``: the arrival's own rule), the event it writes and the journey
    statuses it is allowed in."""

    action: str
    sources: tuple[str | None, ...]
    to: str | None
    to_manual: str | None
    permission: str | None
    event: str
    journey_statuses: tuple[str, ...]


SESSION_MOVES: dict[str, SessionMove] = {
    m.action: m
    for m in (
        # F-08 arrival of a linked appointment of a counting type: on any journey status (PRD req. 15).
        SessionMove("attend", (None,), ATTENDED, None, None, "session_attended", STATUSES),
        SessionMove("complete", (ATTENDED,), SESSION_COMPLETED, None, "journeys.sessions.complete",
                    "session_completed", (ACTIVE,)),
        # A completed session without an appointment (PRD req. 7; Product Owner, 2026-12-19).
        SessionMove("record", (None,), None, SESSION_COMPLETED, "journeys.edit", "session_completed",
                    (ACTIVE,)),
        SessionMove("undo", (SESSION_COMPLETED,), ATTENDED, UNDONE, "journeys.edit", "session_undone", OPEN),
    )
}  # fmt: skip


def session_move_to(action: str, status: str | None, has_appointment: bool) -> str | None:
    """The status ``action`` gives a session in ``status`` (``None``: a new one), or None when the move
    is not allowed."""
    move = SESSION_MOVES.get(action)
    if move is None or status not in move.sources:
        return None
    return move.to if has_appointment else move.to_manual


# The linked appointment statuses the progress reads (F-08's own constants).
APPOINTMENT_SCHEDULED = appointment_status.SCHEDULED
VISITED = (appointment_status.ARRIVED, appointment_status.COMPLETED)
_NO_TIME = datetime.min.replace(tzinfo=UTC)


@dataclass(frozen=True)
class SessionFact:
    """A session as the rules read it."""

    id: int
    status: str
    session_date: date
    completed_at: datetime | None = None


@dataclass(frozen=True)
class LinkedFact:
    """An appointment linked to the journey, as the rules read it."""

    id: int
    status: str
    local_date: date
    starts_at: datetime
    ends_at: datetime


@dataclass(frozen=True)
class Progress:
    done: int  # completed sessions; nothing else counts
    attended: int  # attended, awaiting completion
    planned: int | None
    last_visit: date | None
    next_visit: datetime | None  # the start of the next Scheduled linked appointment
    next_appointment_id: int | None


def progress(
    planned: int | None, sessions: Iterable[SessionFact], linked: Iterable[LinkedFact], now: datetime
) -> Progress:
    """A journey's progress from its stored rows (REQ-TRT-004, BR-TRT-025):

    - done: the completed sessions; an attended or undone session, and a booked, cancelled,
      rescheduled or missed appointment never count. A count above the plan is kept as it is;
    - attended: the sessions awaiting completion;
    - last visit: the latest date of a linked appointment that was arrived or completed (any type)
      and of a completed session;
    - next visit: the earliest linked Scheduled appointment whose slot ends after ``now`` (a slot
      that has not ended cannot be past its cut-off, whichever mode is set)."""
    sessions = list(sessions)
    linked = list(linked)
    done = [s for s in sessions if s.status == SESSION_COMPLETED]
    visits = [a.local_date for a in linked if a.status in VISITED] + [s.session_date for s in done]
    upcoming = sorted(
        (a for a in linked if a.status == APPOINTMENT_SCHEDULED and a.ends_at > now),
        key=lambda a: (a.starts_at, a.id),
    )
    following = upcoming[0] if upcoming else None
    return Progress(
        done=len(done),
        attended=sum(1 for s in sessions if s.status == ATTENDED),
        planned=planned,
        last_visit=max(visits, default=None),
        next_visit=following.starts_at if following else None,
        next_appointment_id=following.id if following else None,
    )


def number_sessions(sessions: Iterable[SessionFact]) -> dict[int, int]:
    """Session id -> its number, 1 to n, for the completed sessions only, in order of session date,
    then completion time, then id. Computed on read, so an undo or a session recorded later with an
    earlier date renumbers the rest; attended and undone sessions carry no number."""
    done = sorted(
        (s for s in sessions if s.status == SESSION_COMPLETED),
        key=lambda s: (s.session_date, s.completed_at or _NO_TIME, s.id),
    )
    return {s.id: number for number, s in enumerate(done, start=1)}


# --- The timeline (F-10-T4; PRD #62 req. 9; REQ-TRT-004, D-33, AC-TRT-03) -------------------------------

JOURNEY_SOURCE = "journey"
APPOINTMENT_SOURCE = "appointment"
CONSULTATION_SOURCE = "consultation"  # a submitted version of a consultation linking the journey (F-09)
NOTE_ADDED = "note_added"
SESSION_EVENT_PREFIX = "session_"
EVENT_LABELS: dict[str, str] = {
    "started": "Journey started",
    "edited": "Journey edited",
    "held": "Put on hold",
    "resumed": "Resumed",
    "completed": "Completed",
    "discontinued": "Discontinued",
    "reopened": "Reopened",
    "note_added": "Note added",
    "session_attended": "Session attended",
    "session_completed": "Session completed",
    "session_undone": "Session completion undone",
}
APPOINTMENT_EVENT_LABELS: dict[str, str] = {
    "booked": "Appointment booked",
    "rescheduled": "Appointment moved",
    "cancelled": "Appointment cancelled",
    "arrived": "Patient arrived",
    "missed": "Appointment missed",
    "missed_closed": "Missed appointment closed",
}


CONSULTATION_SUBMITTED = "consultation_submitted"
CONSULTATION_AMENDED = "consultation_amended"


def consultation_event(number: int) -> tuple[str, str]:
    """The kind and label of a consultation's submitted version ``number`` on a journey's timeline."""
    if number <= 1:
        return CONSULTATION_SUBMITTED, "Consultation submitted"
    return CONSULTATION_AMENDED, f"Consultation amended · version {number}"


@dataclass(frozen=True)
class TimelineItem:
    """One line of a journey's timeline: its own event, an event of a linked appointment or a submitted
    version of a consultation linking it (F-09). Ids, times and labels only; never a note, a reason or
    clinical text (inv#21)."""

    source: str  # JOURNEY_SOURCE, APPOINTMENT_SOURCE or CONSULTATION_SOURCE
    event_id: int  # the row id in its own table (a stable tie-break)
    kind: str
    label: str
    at: datetime
    user: str | None = None
    journey_event_id: int | None = None
    appointment_id: int | None = None
    note_id: int | None = None
    session_id: int | None = None
    fields: str | None = None  # the names of the fields an edit changed
    appointment: dict[str, object] | None = None
    consultation_id: int | None = None
    consultation: dict[str, object] | None = None  # the version number and the doctor (F-09)


def merge_timeline(items: Iterable[TimelineItem]) -> list[TimelineItem]:
    """Newest first; the same moment is ordered by source then row id (both descending), so the order
    is stable whatever order the rows were read in."""
    return sorted(items, key=lambda i: (i.at, i.source, i.event_id), reverse=True)


def filter_timeline(
    items: Iterable[TimelineItem], can_notes: bool, can_sessions: bool, *, can_consultations: bool = True
) -> list[TimelineItem]:
    """Without ``journeys.notes.view``: no ``note_added`` event and no note id on any item. Without
    ``journeys.sessions.view``: no session event. Without ``consultations.view``: no consultation item
    (F-09; the default keeps them, so the callers before F-09 are unchanged)."""
    kept = []
    for i in items:
        if not can_consultations and i.source == CONSULTATION_SOURCE:
            continue
        if not can_notes and i.kind == NOTE_ADDED:
            continue
        if not can_sessions and i.kind.startswith(SESSION_EVENT_PREFIX):
            continue
        kept.append(i if can_notes or i.note_id is None else replace(i, note_id=None))
    return kept
