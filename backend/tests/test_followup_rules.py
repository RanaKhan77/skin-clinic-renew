"""The pure rules of follow-ups (F-16; decision 7910169204 on #106; AC1, AC10; REQ-FUP-008, REQ-FUP-009,
BR-FUP-037, D-15, D-31). No database (inv#9)."""

from datetime import date, timedelta

import pytest

from app.modules.followups import rules
from app.modules.followups.statuses import BOOKED, CLOSED, DONE, DUE, OPEN, OVERDUE

TENTH = date(2027, 3, 10)


def test_ac1_a_follow_up_due_on_the_10th_is_on_the_due_list_from_the_7th_with_a_lead_of_3():
    assert rules.due_list_from(TENTH, 3) == date(2027, 3, 7)
    assert rules.on_due_list(TENTH, date(2027, 3, 7), 3, 7)
    assert not rules.on_due_list(TENTH, date(2027, 3, 6), 3, 7)


def test_ac1_with_a_grace_of_7_it_is_overdue_on_the_18th_and_not_on_the_17th():
    assert rules.overdue_from(TENTH, 7) == date(2027, 3, 18)
    assert rules.on_overdue_list(TENTH, date(2027, 3, 18), 7)
    assert not rules.on_overdue_list(TENTH, date(2027, 3, 17), 7)
    # On the 17th it is still on the Due list; on the 18th it leaves it for the Overdue list.
    assert rules.on_due_list(TENTH, date(2027, 3, 17), 3, 7)
    assert not rules.on_due_list(TENTH, date(2027, 3, 18), 3, 7)


@pytest.mark.parametrize(("lead", "grace"), [(0, 0), (5, 10), (60, 90)])
def test_ac1_both_limits_follow_the_settings(lead, grace):
    first = TENTH - timedelta(days=lead)
    late = TENTH + timedelta(days=grace + 1)
    assert rules.due_list_from(TENTH, lead) == first and rules.overdue_from(TENTH, grace) == late
    assert rules.on_due_list(TENTH, first, lead, grace)
    assert not rules.on_due_list(TENTH, first - timedelta(days=1), lead, grace)
    assert rules.on_overdue_list(TENTH, late, grace)
    assert not rules.on_overdue_list(TENTH, late - timedelta(days=1), grace)


def test_the_status_of_an_open_follow_up_is_due_until_the_grace_has_passed_then_overdue():
    assert rules.status_on(OPEN, TENTH, date(2027, 1, 1), 7) == DUE  # long before the list: still Due
    assert rules.status_on(OPEN, TENTH, date(2027, 3, 17), 7) == DUE
    assert rules.status_on(OPEN, TENTH, date(2027, 3, 18), 7) == OVERDUE


@pytest.mark.parametrize("state", [BOOKED, DONE, CLOSED])
def test_a_booked_done_or_closed_follow_up_shows_its_state_whatever_the_date(state):
    assert rules.status_on(state, TENTH, date(2027, 12, 31), 7) == state


@pytest.mark.parametrize(
    ("state", "action", "after"),
    [
        (OPEN, "book", BOOKED),
        (BOOKED, "rebook", BOOKED),
        (BOOKED, "cancel", OPEN),
        (BOOKED, "missed_closed", OPEN),
        (BOOKED, "arrive", DONE),
        (OPEN, "close", CLOSED),
        (CLOSED, "reopen", OPEN),
    ],
)
def test_the_moves_allowed(state, action, after):
    assert rules.move(state, action) == after


@pytest.mark.parametrize(
    ("state", "action"),
    [
        (BOOKED, "book"),
        (DONE, "book"),
        (CLOSED, "book"),
        (None, "book"),
        (BOOKED, "close"),
        (DONE, "close"),
        (CLOSED, "close"),
        (OPEN, "reopen"),
        (BOOKED, "reopen"),
        (OPEN, "cancel"),
        (OPEN, "arrive"),
        (DONE, "cancel"),
        (OPEN, "unknown"),
    ],
)
def test_the_moves_refused(state, action):
    assert rules.move(state, action) is None


def test_the_notice_window_runs_from_the_day_after_the_last_notice_to_today():
    today = date(2027, 3, 20)
    assert rules.notice_window(date(2027, 3, 17), today, 31) == (date(2027, 3, 18), today)
    assert rules.notice_window(today, today, 31) is None  # already noticed today: nothing new
    # No notice yet: as far back as the cap, so a day missed before the first notice is not lost.
    assert rules.notice_window(None, today, 31) == (today - timedelta(days=30), today)


def test_the_notice_window_goes_back_at_most_the_cap():
    today = date(2027, 3, 20)
    assert rules.notice_window(date(2026, 1, 1), today, 31) == (today - timedelta(days=30), today)


@pytest.mark.parametrize(
    ("planned", "completed", "attended", "left"),
    [(None, 0, 0, 0), (6, 0, 0, 6), (6, 2, 1, 3), (6, 5, 1, 0), (6, 7, 0, 0)],
)
def test_sessions_left_counts_completed_and_attended_against_the_plan(planned, completed, attended, left):
    assert rules.sessions_left(planned, completed, attended) == left
