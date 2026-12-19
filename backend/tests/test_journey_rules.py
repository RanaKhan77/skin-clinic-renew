"""Journey rules without a database (F-10-T1, F-10-T3; PRD #62 req. 2, 3, 3a, 6, 7, 21, 22; tech spec #62
§Testing T1, T3; inv#9): the statuses and their display order, the moves table with the permission each
move needs, the start-date bound, the treatment-required rule and the planned-sessions bound; the
session moves, progress (completed sessions only), last and next visit, and session numbering."""

import subprocess
import sys
from datetime import UTC, date, datetime, timedelta
from itertools import product
from pathlib import Path

import pytest

from app.core.permissions import PERMISSIONS
from app.modules.journeys import rules

A, H, C, D = rules.ACTIVE, rules.ON_HOLD, rules.COMPLETED, rules.DISCONTINUED

# (from, to) -> the one action that makes the move, and the permission it needs.
ALLOWED = {
    (A, H): ("hold", "journeys.edit"),
    (H, A): ("resume", "journeys.edit"),
    (A, C): ("complete", "journeys.close"),
    (H, C): ("complete", "journeys.close"),
    (A, D): ("discontinue", "journeys.cancel"),
    (H, D): ("discontinue", "journeys.cancel"),
    (C, A): ("reopen", "journeys.reopen"),
    (D, A): ("reopen", "journeys.reopen"),
}


def test_the_four_statuses_with_labels_in_display_order():
    assert rules.STATUSES == (A, H, C, D)
    assert rules.STATUS_LABELS == {
        A: "Active", H: "On hold", C: "Completed", D: "Discontinued"
    }  # fmt: skip
    assert sorted([D, C, H, A], key=rules.status_rank) == [A, H, C, D]
    assert len({rules.status_rank(s) for s in rules.STATUSES}) == 4


@pytest.mark.parametrize(("source", "target"), list(product(rules.STATUSES, rules.STATUSES)))
def test_every_pair_of_statuses_is_allowed_or_refused_by_the_table(source, target):
    moves = rules.moves_between(source, target)
    if (source, target) in ALLOWED:
        action, permission = ALLOWED[(source, target)]
        assert [m.action for m in moves] == [action]
        assert moves[0].permission == permission
        assert rules.move_for(source, action) == moves[0]
    else:
        assert moves == ()


def test_completed_and_discontinued_reach_active_only_by_reopen():
    for closed in (C, D):
        assert [m.action for m in rules.moves_between(closed, A)] == ["reopen"]
        for action in ("hold", "resume", "complete", "discontinue"):
            assert rules.move_for(closed, action) is None, (closed, action)
        assert rules.moves_between(closed, H) == ()
    assert rules.moves_between(C, D) == () and rules.moves_between(D, C) == ()


def test_each_move_names_its_permission_event_and_required_text():
    assert set(rules.MOVES) == {"hold", "resume", "complete", "discontinue", "reopen"}
    expected = {
        "hold": ("journeys.edit", "held", None, H),
        "resume": ("journeys.edit", "resumed", None, A),
        "complete": ("journeys.close", "completed", "notes", C),
        "discontinue": ("journeys.cancel", "discontinued", "notes", D),
        "reopen": ("journeys.reopen", "reopened", "reason", A),
    }
    for action, (permission, event, text_field, to) in expected.items():
        move = rules.MOVES[action]
        assert (move.permission, move.event, move.text_field, move.to) == (permission, event, text_field, to)
        assert move.permission in PERMISSIONS
        assert move.event in rules.EVENT_KINDS


def test_a_move_not_in_the_table_is_refused():
    assert rules.move_for(A, "resume") is None
    assert rules.move_for(H, "hold") is None
    assert rules.move_for(A, "reopen") is None
    assert rules.move_for(A, "unknown") is None


def test_only_open_journeys_are_editable():
    assert [s for s in rules.STATUSES if rules.editable(s)] == [A, H]


TODAY = date(2026, 12, 19)


@pytest.mark.parametrize(
    ("start", "max_days", "ok"),
    [
        (TODAY, 0, True),  # the limit 0 allows today
        (TODAY + timedelta(days=1), 0, False),  # one day past the limit 0
        (TODAY - timedelta(days=1), 0, True),
        (TODAY + timedelta(days=30), 30, True),  # at the limit
        (TODAY + timedelta(days=31), 30, False),  # one day past it
        (TODAY - timedelta(days=3650), 30, True),  # no lower bound
    ],
)
def test_the_start_date_bound(start, max_days, ok):
    assert rules.start_date_ok(start, TODAY, max_days) is ok


def test_the_treatment_is_required_only_while_the_setting_is_on():
    assert rules.treatment_required(True, None) is True
    assert rules.treatment_required(True, 5) is False
    assert rules.treatment_required(False, None) is False
    assert rules.treatment_required(False, 5) is False


@pytest.mark.parametrize(("value", "ok"), [(None, True), (1, True), (6, True), (999, True), (0, False),
                                           (-1, False), (1000, False)])  # fmt: skip
def test_planned_sessions_are_empty_or_one_to_the_cap(value, ok):
    assert rules.planned_sessions_ok(value) is ok


# --- Sessions, progress and numbering (F-10-T3; task #65 AC1; PRD #62 req. 7, 8, 22; REQ-TRT-004;
# BR-TRT-025; tech spec #62 §Testing T3) ------------------------------------------------------------

S = rules.SessionFact
L = rules.LinkedFact
NOW = datetime(2026, 12, 19, 10, 0, tzinfo=UTC)
DAY = date(2026, 12, 19)


def _at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=UTC)


def _linked(ident: int, status: str, day: date, hour: int, minutes: int = 15) -> rules.LinkedFact:
    return L(ident, status, day, _at(day, hour), _at(day, hour) + timedelta(minutes=minutes))


def test_the_session_moves_table():
    att, done, undone = rules.ATTENDED, rules.SESSION_COMPLETED, rules.UNDONE
    assert rules.session_move_to("attend", None, True) == att
    assert rules.session_move_to("attend", None, False) is None  # an attended session has an appointment
    assert rules.session_move_to("complete", att, True) == done
    assert rules.session_move_to("record", None, False) == done
    assert rules.session_move_to("record", None, True) is None  # recorded only without an appointment
    assert rules.session_move_to("undo", done, True) == att  # an appointment session returns to attended
    assert rules.session_move_to("undo", done, False) == undone  # a manual one is undone for good
    refused = [
        ("complete", done, True), ("complete", undone, False), ("complete", None, True), ("undo", att, True),
        ("undo", undone, False), ("attend", att, True), ("unknown", att, True),
    ]  # fmt: skip
    for action, status, has in refused:
        assert rules.session_move_to(action, status, has) is None, (action, status, has)


def test_each_session_move_names_its_permission_event_and_journey_statuses():
    expected = {
        "attend": (None, "session_attended", rules.STATUSES),
        "complete": ("journeys.sessions.complete", "session_completed", (A,)),
        "record": ("journeys.edit", "session_completed", (A,)),
        "undo": ("journeys.edit", "session_undone", (A, H)),
    }
    assert set(rules.SESSION_MOVES) == set(expected)
    for action, (permission, event, statuses) in expected.items():
        move = rules.SESSION_MOVES[action]
        assert (move.permission, move.event, move.journey_statuses) == (permission, event, statuses)
        assert move.permission is None or move.permission in PERMISSIONS
        assert move.event in rules.EVENT_KINDS


def test_progress_counts_completed_sessions_only():
    sessions = [
        S(1, "completed", DAY - timedelta(days=9), _at(DAY - timedelta(days=9), 9)),
        S(2, "attended", DAY - timedelta(days=2)),
        S(3, "undone", DAY - timedelta(days=5)),
        S(4, "completed", DAY - timedelta(days=4), _at(DAY - timedelta(days=4), 9)),
        S(5, "attended", DAY - timedelta(days=1)),
    ]
    # Booked, cancelled, rescheduled (still scheduled) and missed appointments never count.
    linked = [
        _linked(11, "scheduled", DAY + timedelta(days=3), 9),
        _linked(12, "cancelled", DAY - timedelta(days=3), 9),
        _linked(13, "missed", DAY - timedelta(days=6), 9),
        _linked(14, "scheduled", DAY + timedelta(days=10), 9),
    ]
    got = rules.progress(6, sessions, linked, NOW)
    assert (got.done, got.attended, got.planned) == (2, 2, 6)


def test_progress_without_sessions_or_a_plan():
    got = rules.progress(None, [], [], NOW)
    assert got == rules.Progress(0, 0, None, None, None, None)
    got = rules.progress(None, [S(1, "completed", DAY, _at(DAY, 9))], [], NOW)
    assert (got.done, got.planned) == (1, None)  # no plan: the count only


def test_a_count_above_the_plan_is_kept():
    sessions = [
        S(i, "completed", DAY - timedelta(days=i), _at(DAY - timedelta(days=i), 9)) for i in range(1, 8)
    ]
    got = rules.progress(6, sessions, [], NOW)
    assert (got.done, got.planned) == (7, 6)


def test_last_visit_is_the_latest_arrived_or_completed_appointment_or_completed_session():
    linked = [
        _linked(1, "arrived", DAY - timedelta(days=6), 9),
        _linked(2, "completed", DAY - timedelta(days=4), 9),  # any type, arrived or completed
        _linked(3, "cancelled", DAY - timedelta(days=1), 9),  # never a visit
        _linked(4, "missed", DAY - timedelta(days=2), 9),
    ]
    assert rules.progress(None, [], linked, NOW).last_visit == DAY - timedelta(days=4)
    later = [S(9, "completed", DAY - timedelta(days=3), _at(DAY, 8))]
    assert rules.progress(None, later, linked, NOW).last_visit == DAY - timedelta(days=3)
    # An attended or undone session is not a completed one, so it does not set the last visit here.
    other = [S(8, "attended", DAY), S(7, "undone", DAY - timedelta(days=1))]
    assert rules.progress(None, other, linked, NOW).last_visit == DAY - timedelta(days=4)
    assert rules.progress(None, [], [], NOW).last_visit is None


def test_next_visit_is_the_earliest_scheduled_appointment_whose_slot_has_not_ended():
    linked = [
        _linked(1, "scheduled", DAY + timedelta(days=5), 9),
        _linked(2, "scheduled", DAY + timedelta(days=2), 11),
        _linked(3, "scheduled", DAY, 9, minutes=30),  # 09:00-09:30 today: ended before NOW (10:00)
        _linked(4, "arrived", DAY + timedelta(days=1), 9),
        _linked(5, "cancelled", DAY + timedelta(days=1), 8),
    ]
    got = rules.progress(None, [], linked, NOW)
    assert (got.next_visit, got.next_appointment_id) == (_at(DAY + timedelta(days=2), 11), 2)
    # A slot under way now has not ended: it is still the next visit.
    running = [*linked, _linked(6, "scheduled", DAY, 9, minutes=90)]  # 09:00-10:30
    assert rules.progress(None, [], running, NOW).next_appointment_id == 6
    ended = [_linked(7, "scheduled", DAY, 9, minutes=60)]  # ends exactly at NOW
    got = rules.progress(None, [], ended, NOW)
    assert (got.next_visit, got.next_appointment_id) == (None, None)


def test_sessions_are_numbered_by_date_then_completion_time_then_id():
    d1, d2 = DAY - timedelta(days=10), DAY - timedelta(days=3)
    sessions = [
        S(30, "completed", d2, _at(DAY, 9)),
        S(10, "completed", d1, _at(DAY, 12)),  # earliest date, though completed last
        S(21, "completed", d2, _at(DAY, 8)),  # same date, completed earlier
        S(20, "completed", d2, _at(DAY, 9)),  # same date and time as 30: the lower id first
        S(40, "attended", d1),
        S(50, "undone", d1),
    ]
    assert rules.number_sessions(sessions) == {10: 1, 21: 2, 20: 3, 30: 4}


def test_numbering_closes_up_after_an_undo_and_a_later_recorded_earlier_date():
    first = [S(1, "completed", DAY - timedelta(days=9), _at(DAY, 8)),
             S(2, "completed", DAY - timedelta(days=6), _at(DAY, 8)),
             S(3, "completed", DAY - timedelta(days=3), _at(DAY, 8))]  # fmt: skip
    assert rules.number_sessions(first) == {1: 1, 2: 2, 3: 3}
    undone = [first[0], S(2, "undone", DAY - timedelta(days=6)), first[2]]
    assert rules.number_sessions(undone) == {1: 1, 3: 2}
    back_to_attended = [first[0], S(2, "attended", DAY - timedelta(days=6)), first[2]]
    assert rules.number_sessions(back_to_attended) == {1: 1, 3: 2}
    earlier = [*first, S(4, "completed", DAY - timedelta(days=20), _at(DAY, 9))]
    assert rules.number_sessions(earlier) == {4: 1, 1: 2, 2: 3, 3: 4}
    assert rules.number_sessions([]) == {}


# --- The timeline: merge order and the permission filter (F-10-T4; PRD #62 req. 9; AC-TRT-03) --------

T0 = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def item(source: str, event_id: int, kind: str, minutes: int = 0, **extra: object) -> rules.TimelineItem:
    return rules.TimelineItem(
        source=source, event_id=event_id, kind=kind, label=kind, at=T0 + timedelta(minutes=minutes), **extra
    )  # type: ignore[arg-type]


J, AP = rules.JOURNEY_SOURCE, rules.APPOINTMENT_SOURCE


def test_the_timeline_is_newest_first_and_the_same_moment_orders_by_source_then_id():
    items = [
        item(J, 1, "started", 0),
        item(AP, 7, "booked", 5),
        item(J, 2, "held", 5),
        item(J, 3, "resumed", 5),
        item(AP, 8, "arrived", 10),
    ]
    got = [(i.source, i.event_id) for i in rules.merge_timeline(items)]
    assert got == [(AP, 8), (J, 3), (J, 2), (AP, 7), (J, 1)]
    # The order does not depend on the order the rows were read in.
    assert [(i.source, i.event_id) for i in rules.merge_timeline(reversed(items))] == got
    assert rules.merge_timeline([]) == []


def test_every_event_kind_has_a_label_and_no_label_carries_text():
    assert set(rules.EVENT_LABELS) == set(rules.EVENT_KINDS)
    assert set(rules.APPOINTMENT_EVENT_LABELS) == {
        "booked", "rescheduled", "cancelled", "arrived", "missed", "missed_closed"
    }  # fmt: skip


def _mixed() -> list[rules.TimelineItem]:
    return [
        item(J, 1, "started", 0),
        item(J, 2, "note_added", 1, note_id=11),
        item(J, 3, "completed", 2, note_id=12),
        item(J, 4, "session_attended", 3, session_id=21),
        item(J, 5, "session_completed", 4, session_id=21),
        item(J, 6, "session_undone", 5, session_id=21, note_id=13),
        item(AP, 9, "arrived", 6, appointment_id=31),
    ]


def test_without_the_notes_right_no_note_event_and_no_note_id_remain():
    got = rules.filter_timeline(_mixed(), can_notes=False, can_sessions=True)
    assert [i.kind for i in got] == [
        "started", "completed", "session_attended", "session_completed", "session_undone", "arrived"
    ]  # fmt: skip
    assert all(i.note_id is None for i in got)
    assert [i.session_id for i in got if i.kind.startswith("session_")] == [21, 21, 21]


def test_without_the_sessions_right_no_session_event_remains():
    got = rules.filter_timeline(_mixed(), can_notes=True, can_sessions=False)
    assert [i.kind for i in got] == ["started", "note_added", "completed", "arrived"]
    assert [i.note_id for i in got] == [None, 11, 12, None]
    assert got[-1].appointment_id == 31  # appointment events are not session events


def test_with_both_rights_nothing_is_dropped_and_with_neither_only_plain_items_stay():
    assert rules.filter_timeline(_mixed(), True, True) == _mixed()
    got = rules.filter_timeline(_mixed(), False, False)
    assert [i.kind for i in got] == ["started", "completed", "arrived"]
    assert all(i.note_id is None and i.session_id is None for i in got)


def test_the_rules_module_imports_no_database_or_orm_module():
    """inv#9, review #65 F2: importing ``rules`` alone loads neither SQLAlchemy nor any ORM model."""
    code = (
        "import sys, app.modules.journeys.rules; "
        "print(sorted(m for m in sys.modules if m.split('.')[0] == 'sqlalchemy' or m.endswith('.models') "
        "or '.models.' in m))"
    )
    backend = Path(rules.__file__).resolve().parents[3]
    done = subprocess.run(
        [sys.executable, "-c", code], cwd=backend, capture_output=True, text=True, check=True
    )
    assert done.stdout.strip() == "[]"
