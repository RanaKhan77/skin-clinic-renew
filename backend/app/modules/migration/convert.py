"""Source value conversions (F-05-T04; PRD #36 req. 5; REQ-MIG-108; tech spec #36 §Architecture).

- text: trimmed, inner spacing kept; empty becomes ``None``;
- flags: Yes/No, Y/N, True/False, 1/0, Active/Inactive and the booleans;
- whole numbers and exact decimals (``Decimal(str(v))``, never float arithmetic, inv#10);
- dates and times stored as text or as date-times: the placeholder date 1 January 1900 becomes
  empty, a local date-time becomes UTC in the branch's time zone, and only the time part of a
  time-of-day column is kept;
- weekdays by English name (Monday is 0, as ``doctor_schedule.weekday``).

A value that cannot be read raises ``Unparsed``; the loader lists it (rule code and field, never the
value) and keeps the source row in ``legacy_record``.
"""

from datetime import UTC, date, datetime, time
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo

PLACEHOLDER_DATE = date(1900, 1, 1)

# Accepted text forms (day first where the order is ambiguous: the source is an Indian install).
DATETIME_FORMATS = (
    "%Y-%m-%d %H:%M:%S.%f",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S.%f",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y %I:%M:%S %p",
    "%d/%m/%Y %H:%M",
    "%d/%m/%Y %I:%M %p",
    "%d/%m/%Y",
    "%d-%m-%Y %H:%M:%S",
    "%d-%m-%Y",
)
TIME_FORMATS = ("%H:%M:%S.%f", "%H:%M:%S", "%H:%M", "%I:%M:%S %p", "%I:%M %p", "%I:%M%p")
TRUE_WORDS = frozenset({"1", "y", "yes", "true", "t", "active", "enabled"})
FALSE_WORDS = frozenset({"0", "n", "no", "false", "f", "inactive", "disabled", "blocked", "deleted"})
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


class Unparsed(ValueError):
    """A source value in a form the converters do not accept. Its message never holds the value."""


def text(value: Any) -> str | None:
    if value is None:
        return None
    result = str(value).strip()
    return result or None


def flag(value: Any) -> bool | None:
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (int, Decimal)) and value in (0, 1):
        return bool(value)
    word = str(value).strip().casefold()
    if not word:
        return None
    if word in TRUE_WORDS:
        return True
    if word in FALSE_WORDS:
        return False
    raise Unparsed("unparsed_flag")


def whole(value: Any) -> int | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool):
        raise Unparsed("unparsed_number")
    number = decimal(value)
    if number is None or number != number.to_integral_value():
        raise Unparsed("unparsed_number")
    return int(number)


def decimal(value: Any) -> Decimal | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool):
        raise Unparsed("unparsed_number")
    try:
        number = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except InvalidOperation:
        raise Unparsed("unparsed_number") from None
    if not number.is_finite():
        raise Unparsed("unparsed_number")
    return number


def _datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        found = value
    elif isinstance(value, date):
        found = datetime(value.year, value.month, value.day)
    else:
        raw = str(value).strip()
        if not raw:
            return None
        for form in DATETIME_FORMATS:
            try:
                found = datetime.strptime(raw, form)
                break
            except ValueError:
                continue
        else:
            raise Unparsed("unparsed_date")
    return None if found.date() == PLACEHOLDER_DATE else found


def local_to_utc(value: Any, time_zone: str) -> datetime | None:
    """A local date-time of the branch as UTC; the 1 January 1900 placeholder is empty."""
    found = _datetime(value)
    if found is None:
        return None
    if found.tzinfo is None:
        found = found.replace(tzinfo=ZoneInfo(time_zone))
    return found.astimezone(UTC)


def time_part(value: Any) -> time | None:
    """The time of day of a time column (its stored date, often 1 January 1900, is ignored)."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.time().replace(tzinfo=None)
    if isinstance(value, time):
        return value.replace(tzinfo=None)
    raw = str(value).strip()
    if not raw:
        return None
    for form in TIME_FORMATS:
        try:
            return datetime.strptime(raw, form).time()
        except ValueError:
            continue
    for form in DATETIME_FORMATS:
        try:
            return datetime.strptime(raw, form).time()
        except ValueError:
            continue
    raise Unparsed("unparsed_time")


def weekday(value: Any) -> int:
    """Monday 0 to Sunday 6, from an English day name or its first three letters. A number is not
    accepted: the source's numbering is not known, so it is listed for the clinic."""
    word = (text(value) or "").casefold()
    for index, name in enumerate(WEEKDAYS):
        if word in (name, name[:3]):
            return index
    raise Unparsed("unparsed_weekday")
