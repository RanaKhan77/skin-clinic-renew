"""The pure rules of follow-ups (F-16; decision 7910169204 on #106; REQ-FUP-008, REQ-FUP-009, BR-FUP-037;
D-15, D-31; AC1, AC10). No database import (inv#9): the settings' values and the branch's date are given.

- A follow-up appears on the Due list ``lead_days`` before its due date and is Overdue once
  ``grace_days`` have passed after it: due on the 10th with a lead of 3 and a grace of 7, it is listed
  from the 7th and Overdue from the 18th (``due_list_from``, ``overdue_from``, ``status_on``).
- ``move`` is the one table of state changes: book (open to booked), rebook (the link moves; stays
  booked), cancel and missed_closed (booked back to open), arrive (booked to done), close (open to
  closed) and reopen (closed to open).
- ``notice_window``: the overdue dates a run of the daily job counts as newly overdue, from the day
  after the branch's last notice to today, at most ``cap`` days back (also with no notice yet).
- ``sessions_left``: a session plan not finished (completed and attended sessions below the plan).
"""

from datetime import date, timedelta

from app.modules.followups.statuses import BOOKED, CLOSED, DONE, DUE, OPEN, OVERDUE

MOVES: dict[tuple[str, str], str] = {
    (OPEN, "book"): BOOKED,
    (BOOKED, "rebook"): BOOKED,
    (BOOKED, "cancel"): OPEN,
    (BOOKED, "missed_closed"): OPEN,
    (BOOKED, "arrive"): DONE,
    (OPEN, "close"): CLOSED,
    (CLOSED, "reopen"): OPEN,
}


def due_list_from(due_on: date, lead_days: int) -> date:
    """The first day the follow-up is on the Due list."""
    return due_on - timedelta(days=lead_days)


def overdue_from(due_on: date, grace_days: int) -> date:
    """The first day the follow-up is Overdue: the due date plus the grace days has passed."""
    return due_on + timedelta(days=grace_days + 1)


def status_on(state: str, due_on: date | None, today: date, grace_days: int) -> str:
    """The status a screen shows: Due or Overdue for an open follow-up, else its stored state."""
    if state != OPEN or due_on is None:
        return state
    return OVERDUE if today >= overdue_from(due_on, grace_days) else DUE


def on_due_list(due_on: date, today: date, lead_days: int, grace_days: int) -> bool:
    return due_list_from(due_on, lead_days) <= today < overdue_from(due_on, grace_days)


def on_overdue_list(due_on: date, today: date, grace_days: int) -> bool:
    return today >= overdue_from(due_on, grace_days)


def move(state: str | None, action: str) -> str | None:
    """The state after ``action``, or None when the action is not allowed from ``state``."""
    if state is None:
        return None
    return MOVES.get((state, action))


def notice_window(last_notice: date | None, today: date, cap: int) -> tuple[date, date] | None:
    """The first and last overdue date (inclusive) a run counts; None when there is none to count."""
    first = today - timedelta(days=cap - 1)
    if last_notice is not None:
        first = max(first, last_notice + timedelta(days=1))
    return (first, today) if first <= today else None


def sessions_left(planned: int | None, completed: int, attended: int) -> int:
    """Sessions of the plan not yet taken; 0 without a plan."""
    if planned is None:
        return 0
    return max(planned - completed - attended, 0)
