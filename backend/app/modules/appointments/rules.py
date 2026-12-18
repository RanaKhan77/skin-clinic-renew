"""Appointment rules without a database (F-08-T1; PRD #55 req. 1 to 4, 6, 10; tech spec #55
§Architecture "Slots from weekly timings", "Holidays and leave", "Statuses and moves"; inv#9).

One authority for each meaning, unit-tested directly:
- ``slot_length``: the timing's slot length, else the doctor's, else the setting (D-07);
- ``slots_for``: the slot grid of a doctor on a date from the weekly timings (F-04 ``doctor_schedule``)
  that apply on that weekday and inside their validity; a slot never crosses a break or the end;
- ``moment`` and ``is_past``: a slot's local time on the branch clock as a UTC moment, and "past"
  meaning its end is at or before now, so the current slot can still be booked (BR-APT-012);
- ``blocked_by``: whether a period of a doctor falls in a clinic holiday or the doctor's leave;
- ``MOVES`` and ``can_move``: the allowed status moves. Completed is F-09's and never reachable here;
- ``last_end`` and ``missed_cutoff`` (F-08-T3): the moment an appointment not arrived for becomes
  Missed, in each mode of D-31. The screens, the writes and the ``mark-missed`` job share it.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

HOLIDAY: Literal["holiday"] = "holiday"
LEAVE: Literal["leave"] = "leave"

# Allowed status moves (PRD req. 6; REQ-APT-008, BR-APT-015). Reschedule is an event, not a status.
MOVES: dict[str, frozenset[str]] = {"scheduled": frozenset({"arrived", "cancelled", "missed"})}


@dataclass(frozen=True)
class Timing:
    """A weekly timing with the column names of F-04's ``doctor_schedule`` (whose rows work too)."""

    weekday: int  # 0 Monday to 6 Sunday
    start_time: time
    end_time: time
    slot_minutes: int | None = None
    break_start: time | None = None
    break_end: time | None = None
    valid_from: date | None = None
    valid_to: date | None = None


@dataclass(frozen=True)
class Slot:
    """One slot in local time on the branch clock."""

    start: time
    end: time
    minutes: int


@dataclass(frozen=True)
class HolidayPeriod:
    id: int
    day: date
    name: str


@dataclass(frozen=True)
class LeavePeriod:
    """Leave of a doctor: whole days from ``date_from`` to ``date_to``, or, with both times, that
    part of a single day."""

    id: int
    doctor_id: int
    date_from: date
    date_to: date
    from_time: time | None = None
    to_time: time | None = None


@dataclass(frozen=True)
class Block:
    kind: Literal["holiday", "leave"]
    id: int
    name: str | None


def slot_length(timing_minutes: int | None, doctor_minutes: int | None, default_minutes: int) -> int:
    """The slot length of a timing: its own, else the doctor's, else the setting (D-07)."""
    for minutes in (timing_minutes, doctor_minutes):
        if minutes is not None and minutes > 0:
            return minutes
    return default_minutes


def applies_on(timing: Any, day: date) -> bool:
    """A timing applies on its weekday inside its validity; an empty bound is open."""
    return bool(
        timing.weekday == day.weekday()
        and (timing.valid_from is None or timing.valid_from <= day)
        and (timing.valid_to is None or day <= timing.valid_to)
    )


def _minutes(at: time) -> int:
    return at.hour * 60 + at.minute


def _clock(minutes: int) -> time:
    return time(minutes // 60, minutes % 60)


def _grid(start: int, end: int, length: int) -> list[Slot]:
    slots = []
    at = start
    while at + length <= end:
        slots.append(Slot(start=_clock(at), end=_clock(at + length), minutes=length))
        at += length
    return slots


def slots_for(
    timings: Iterable[Any], day: date, default_minutes: int, *, doctor_minutes: int | None = None
) -> list[Slot]:
    """The slots of a doctor on ``day`` from their weekly timings at one branch, in time order.

    The grid starts at the timing's start and steps by the slot length; a slot is offered only if it
    ends by the timing's end. With a break the grid stops before it and restarts at its end, so no
    slot overlaps the break. F-04 refuses overlapping timings, so those that apply never overlap."""
    slots: list[Slot] = []
    for timing in timings:
        if not applies_on(timing, day):
            continue
        length = slot_length(timing.slot_minutes, doctor_minutes, default_minutes)
        start, end = _minutes(timing.start_time), _minutes(timing.end_time)
        if timing.break_start is not None and timing.break_end is not None:
            slots += _grid(start, _minutes(timing.break_start), length)
            slots += _grid(_minutes(timing.break_end), end, length)
        else:
            slots += _grid(start, end, length)
    return sorted(slots, key=lambda s: s.start)


def moment(day: date, at: time, zone: str) -> datetime:
    """The UTC moment of a local date and time on the branch clock (stored in UTC, inv#14)."""
    return datetime.combine(day, at, ZoneInfo(zone)).astimezone(UTC)


def local_time(at: datetime, zone: str) -> time:
    """The local clock time of a stored UTC moment on the branch clock."""
    return at.astimezone(ZoneInfo(zone)).time().replace(second=0, microsecond=0)


def slot_end(day: date, slot: Slot, zone: str) -> datetime:
    return moment(day, slot.start, zone) + timedelta(minutes=slot.minutes)


def is_past(day: date, slot: Slot, zone: str, now: datetime) -> bool:
    """A slot is past when its end is at or before now on the branch clock: the current slot is
    still open (BR-APT-012; the walk-in case)."""
    return slot_end(day, slot, zone) <= now


def _overlaps(start: time, end: time, from_time: time, to_time: time) -> bool:
    return start < to_time and end > from_time


def leave_covers(leave: LeavePeriod, day: date, start: time, end: time) -> bool:
    """Whether the leave covers any part of ``start`` to ``end`` on ``day``."""
    if not leave.date_from <= day <= leave.date_to:
        return False
    if leave.from_time is None or leave.to_time is None:
        return True
    return _overlaps(start, end, leave.from_time, leave.to_time)


def blocked_by(
    doctor_id: int,
    day: date,
    start: time,
    end: time,
    holidays: Iterable[HolidayPeriod],
    leave: Iterable[LeavePeriod],
) -> Block | None:
    """The holiday or leave that blocks the period ``start`` to ``end`` of a doctor on ``day``, or
    None. ``holidays`` are the branch's; a holiday is named before a leave. The one test of "this
    slot or appointment falls in a blocked period" (the day view, the save's clashes and the
    Needs attention list)."""
    for holiday in holidays:
        if holiday.day == day:
            return Block(HOLIDAY, holiday.id, holiday.name)
    for period in leave:
        if period.doctor_id == doctor_id and leave_covers(period, day, start, end):
            return Block(LEAVE, period.id, None)
    return None


def leave_overlaps(a: LeavePeriod, b: LeavePeriod) -> bool:
    """Two leaves of one doctor overlap when their dates meet and, unless both are part-day leaves
    whose times only touch or are apart, their times meet."""
    if a.date_to < b.date_from or b.date_to < a.date_from:
        return False
    if a.from_time is None or a.to_time is None or b.from_time is None or b.to_time is None:
        return True
    return _overlaps(a.from_time, a.to_time, b.from_time, b.to_time)


def can_move(current: str, target: str) -> bool:
    return target in MOVES.get(current, frozenset())


# --- The missed cut-off (F-08-T3; PRD #55 req. 15; D-31; REQ-APT-011, BR-APT-014) -----------------

END_OF_DAY = "end_of_day"
MINUTES_AFTER_SLOT = "minutes_after_slot"
NEXT_MORNING = "next_morning"
CUTOFF_MODES = (END_OF_DAY, MINUTES_AFTER_SLOT, NEXT_MORNING)


def last_end(timings: Iterable[Any], day: date) -> time | None:
    """The end of the doctor's last timing that applies on ``day`` at one branch, or None: "the end of
    the clinic day" is per doctor and branch, never a clinic-wide closing time."""
    ends = [t.end_time for t in timings if applies_on(t, day)]
    return max(ends) if ends else None


def missed_cutoff(
    mode: str,
    minutes: int,
    morning_time: time,
    appointment: Any,
    last_timing_end: time | None,
    zone: str,
) -> datetime:
    """The cut-off moment (UTC) after which a Scheduled appointment not arrived for is Missed.

    - ``end_of_day``: the end of the doctor's last timing that day at the branch; the appointment's
      own end when that is later (an overbooking, or timings changed after booking) or no timing
      applies;
    - ``minutes_after_slot``: the appointment's end plus ``minutes`` (0: the slot's end);
    - ``next_morning``: the next calendar day after its date at ``morning_time`` on the branch clock.
    """
    ends_at: datetime = appointment.ends_at.astimezone(UTC)
    if mode == END_OF_DAY:
        if last_timing_end is None:
            return ends_at
        return max(moment(appointment.local_date, last_timing_end, zone), ends_at)
    if mode == MINUTES_AFTER_SLOT:
        return ends_at + timedelta(minutes=minutes)
    if mode == NEXT_MORNING:
        return moment(appointment.local_date + timedelta(days=1), morning_time, zone)
    raise ValueError(f"unknown missed cut-off mode: {mode}")


def is_missed(cutoff: datetime, now: datetime) -> bool:
    """The cut-off has passed: at the cut-off moment the appointment is Missed."""
    return cutoff <= now
