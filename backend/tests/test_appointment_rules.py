"""The appointment rules without a database (F-08-T1; task #56 AC2; PRD #55 req. 1 to 4, 6; tech spec #55
§Architecture "Slots from weekly timings", "Holidays and leave", "Statuses and moves"; inv#9).

The slot grid from a doctor's weekly timings, the slot length chain (timing, else doctor, else the
setting), the validity bounds and weekday, the break and the end, the past-slot rule on the branch
clock (the current slot can still be booked), holiday and part-day leave blocking, and the allowed
status moves (Completed is not reachable from F-08).
"""

import ast
from datetime import UTC, date, datetime, time
from pathlib import Path

import pytest

from app.modules.appointments import rules
from app.modules.appointments.rules import HolidayPeriod, LeavePeriod, Slot, Timing

MONDAY = date(2031, 1, 6)  # a Monday
TUESDAY = date(2031, 1, 7)
ZONE = "Asia/Kolkata"  # UTC+05:30


def _starts(slots: list[Slot]) -> list[str]:
    return [s.start.strftime("%H:%M") for s in slots]


# --- Slot length chain (D-07) ---------------------------------------------------------------------


def test_slot_length_is_the_timing_then_the_doctor_then_the_setting():
    assert rules.slot_length(20, 30, 15) == 20
    assert rules.slot_length(None, 30, 15) == 30
    assert rules.slot_length(None, None, 15) == 15


def test_the_grid_uses_the_slot_length_chain():
    timing = Timing(weekday=0, start_time=time(9), end_time=time(10))
    assert _starts(rules.slots_for([timing], MONDAY, 15)) == ["09:00", "09:15", "09:30", "09:45"]
    assert _starts(rules.slots_for([timing], MONDAY, 15, doctor_minutes=30)) == ["09:00", "09:30"]
    own = Timing(weekday=0, start_time=time(9), end_time=time(10), slot_minutes=20)
    assert _starts(rules.slots_for([own], MONDAY, 15, doctor_minutes=30)) == ["09:00", "09:20", "09:40"]


# --- The grid -------------------------------------------------------------------------------------


def test_grid_without_a_break_stops_before_the_end():
    timing = Timing(weekday=0, start_time=time(9), end_time=time(10, 10), slot_minutes=20)
    slots = rules.slots_for([timing], MONDAY, 15)
    # 10:00 would end at 10:20, past the end: not offered.
    assert _starts(slots) == ["09:00", "09:20", "09:40"]
    assert slots[0] == Slot(start=time(9), end=time(9, 20), minutes=20)
    assert slots[-1].end == time(10)


def test_grid_with_a_break_restarts_after_it_and_never_crosses_it():
    timing = Timing(
        weekday=0,
        start_time=time(9),
        end_time=time(12),
        slot_minutes=30,
        break_start=time(10, 15),
        break_end=time(11),
    )
    # 10:00 would run into the break (10:00 to 10:30): not offered. The grid restarts at 11:00.
    assert _starts(rules.slots_for([timing], MONDAY, 15)) == ["09:00", "09:30", "11:00", "11:30"]


def test_two_timings_on_one_day_give_both_grids_in_order():
    evening = Timing(weekday=0, start_time=time(17), end_time=time(18), slot_minutes=30)
    morning = Timing(weekday=0, start_time=time(9), end_time=time(10), slot_minutes=30)
    assert _starts(rules.slots_for([evening, morning], MONDAY, 15)) == ["09:00", "09:30", "17:00", "17:30"]


def test_weekday_follows_f04_zero_is_monday():
    timing = Timing(weekday=1, start_time=time(9), end_time=time(10), slot_minutes=30)
    assert rules.slots_for([timing], MONDAY, 15) == []
    assert _starts(rules.slots_for([timing], TUESDAY, 15)) == ["09:00", "09:30"]


@pytest.mark.parametrize(
    ("valid_from", "valid_to", "offered"),
    [
        (None, None, True),
        (MONDAY, None, True),  # first day included
        (None, MONDAY, True),  # last day included
        (date(2031, 1, 7), None, False),  # starts the next day
        (None, date(2031, 1, 5), False),  # ended the day before
        (date(2030, 12, 1), date(2031, 2, 1), True),
    ],
)
def test_validity_bounds_are_inclusive_and_open_when_empty(valid_from, valid_to, offered):
    timing = Timing(
        weekday=0,
        start_time=time(9),
        end_time=time(9, 30),
        slot_minutes=30,
        valid_from=valid_from,
        valid_to=valid_to,
    )
    assert bool(rules.slots_for([timing], MONDAY, 15)) is offered


def test_a_date_outside_every_timing_has_no_slot():
    assert rules.slots_for([], MONDAY, 15) == []


def test_timings_with_the_f04_column_names_are_accepted():
    """The service passes F-04's ``doctor_schedule`` rows; any object with those fields works."""

    class Row:
        weekday = 0
        start_time = time(9)
        end_time = time(9, 30)
        slot_minutes = None
        break_start = None
        break_end = None
        valid_from = None
        valid_to = None

    assert _starts(rules.slots_for([Row()], MONDAY, 15)) == ["09:00", "09:15"]


# --- Local time on the branch clock and the past-slot rule ---------------------------------------


def test_a_slot_moment_is_the_local_time_in_utc():
    assert rules.moment(MONDAY, time(9), ZONE) == datetime(2031, 1, 6, 3, 30, tzinfo=UTC)


def test_past_slot_boundary_the_current_slot_can_still_be_booked():
    slot = Slot(start=time(9), end=time(9, 15), minutes=15)
    at = lambda h, m, s=0: datetime(2031, 1, 6, h, m, s, tzinfo=UTC)  # noqa: E731
    # 09:00 to 09:15 local is 03:30 to 03:45 UTC.
    assert rules.is_past(MONDAY, slot, ZONE, at(3, 29)) is False  # before it starts
    assert rules.is_past(MONDAY, slot, ZONE, at(3, 40)) is False  # the current slot
    assert rules.is_past(MONDAY, slot, ZONE, at(3, 44, 59)) is False
    assert rules.is_past(MONDAY, slot, ZONE, at(3, 45)) is True  # its end has come: past
    assert rules.is_past(MONDAY, slot, ZONE, at(4, 0)) is True


def test_past_uses_the_branch_zone_not_utc():
    slot = Slot(start=time(23), end=time(23, 15), minutes=15)
    # 23:00 local on Monday is 17:30 UTC on Monday: at 18:00 UTC the slot is over.
    assert rules.is_past(MONDAY, slot, ZONE, datetime(2031, 1, 6, 17, 40, tzinfo=UTC)) is False
    assert rules.is_past(MONDAY, slot, ZONE, datetime(2031, 1, 6, 18, 0, tzinfo=UTC)) is True
    assert rules.is_past(MONDAY, slot, "UTC", datetime(2031, 1, 6, 18, 0, tzinfo=UTC)) is False


# --- Holidays and leave ---------------------------------------------------------------------------

DOCTOR = 7
OTHER_DOCTOR = 8


def test_a_holiday_blocks_every_slot_of_every_doctor_that_day():
    holiday = HolidayPeriod(id=1, day=MONDAY, name="Invented Festival")
    for doctor in (DOCTOR, OTHER_DOCTOR):
        block = rules.blocked_by(doctor, MONDAY, time(9), time(9, 15), [holiday], [])
        assert block is not None and (block.kind, block.id, block.name) == ("holiday", 1, "Invented Festival")
    assert rules.blocked_by(DOCTOR, TUESDAY, time(9), time(9, 15), [holiday], []) is None


def test_whole_day_leave_blocks_that_doctor_on_every_day_of_the_range():
    leave = LeavePeriod(id=3, doctor_id=DOCTOR, date_from=MONDAY, date_to=TUESDAY)
    for day in (MONDAY, TUESDAY):
        block = rules.blocked_by(DOCTOR, day, time(17), time(17, 15), [], [leave])
        assert block is not None and (block.kind, block.id) == ("leave", 3)
    assert rules.blocked_by(DOCTOR, date(2031, 1, 8), time(9), time(9, 15), [], [leave]) is None
    assert rules.blocked_by(OTHER_DOCTOR, MONDAY, time(9), time(9, 15), [], [leave]) is None


def test_part_day_leave_blocks_only_the_slots_that_overlap_it():
    leave = LeavePeriod(
        id=4, doctor_id=DOCTOR, date_from=MONDAY, date_to=MONDAY, from_time=time(10), to_time=time(11)
    )

    def blocked(start: time, end: time) -> bool:
        return rules.blocked_by(DOCTOR, MONDAY, start, end, [], [leave]) is not None

    assert not blocked(time(9, 45), time(10))  # ends as the leave starts
    assert blocked(time(9, 50), time(10, 5))  # runs into it
    assert blocked(time(10), time(10, 15))
    assert blocked(time(10, 45), time(11))
    assert blocked(time(10, 55), time(11, 10))  # starts inside it
    assert not blocked(time(11), time(11, 15))  # starts as it ends


def test_a_holiday_is_named_before_a_leave_on_the_same_slot():
    holiday = HolidayPeriod(id=1, day=MONDAY, name="Invented Festival")
    leave = LeavePeriod(id=3, doctor_id=DOCTOR, date_from=MONDAY, date_to=MONDAY)
    block = rules.blocked_by(DOCTOR, MONDAY, time(9), time(9, 15), [holiday], [leave])
    assert block is not None and block.kind == "holiday"


# --- Status moves (PRD req. 6; BR-APT-015) -------------------------------------------------------


def test_the_moves_table_allows_only_scheduled_to_arrived_cancelled_or_missed():
    assert rules.MOVES == {"scheduled": frozenset({"arrived", "cancelled", "missed"})}
    for target in ("arrived", "cancelled", "missed"):
        assert rules.can_move("scheduled", target)
    for current in ("arrived", "cancelled", "missed", "completed"):
        for target in ("scheduled", "arrived", "cancelled", "missed", "completed"):
            assert not rules.can_move(current, target), (current, target)


def test_completed_is_not_reachable_from_f08():
    assert not any(rules.can_move(s, "completed") for s in ("scheduled", "arrived", "cancelled", "missed"))
    # No F-08 code assigns the Completed status (set by the consultation, F-09).
    package = Path(rules.__file__).parent
    for path in package.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign | ast.AnnAssign):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                if any(isinstance(t, ast.Attribute) and t.attr == "status" for t in targets):
                    value = node.value
                    assert not (isinstance(value, ast.Name) and value.id == "COMPLETED") and not (
                        isinstance(value, ast.Constant) and value.value == "completed"
                    ), path
