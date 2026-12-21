"""Number series engine and administration (F-03-T03; REQ-REG-002, D-04, Master PRD §11 Numbering;
tech spec #19 req. 8, 9 and 12).

The series catalogue below holds the keys and their default formats; the formats in use live in
``number_series`` rows, which an administrator edits, and the last numbers in
``number_series_counter`` rows, one per period (``""`` for a series that never resets, the
financial year such as ``2026-27`` otherwise). F-05 loads the current application's last numbers
into those counters; numbering continues after them.

``next_number`` runs inside the caller's transaction: it takes the counter row under a row lock
(``UPDATE … RETURNING``), so a save that rolls back releases its number (no gap) and two saves of
the same series wait for each other and never share a number. PostgreSQL sequences are not used:
they leave gaps when a save fails and cannot restart per financial year.

Pattern tokens: ``{branch}`` (the branch code), ``{fy}`` (the financial-year label of the moment
the number is taken, in the branch's time zone) and ``{number}`` (required; padded with zeros to
``padding`` digits). A series that restarts every financial year must show ``{fy}``, so its numbers
never repeat across years.
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, NotFound
from app.core.request_context import Actor
from app.core.scoping import ensure_visible
from app.core.versioning import check_version
from app.modules.audit.service import record_event
from app.modules.org.models import Branch
from app.modules.settings.models import RESET_RULES, NumberSeries, NumberSeriesCounter
from app.modules.settings.service import get_setting

MAX_PADDING = 12
ISSUE_ATTEMPTS = 3  # next_number: tries when the reset rule changes while it waits (Verify O3)
# The highest next number an administrator may set: it keeps every formatted number within
# MAX_PADDING digits and the counter far inside the bigint range (Verify R3).
MAX_NEXT_NUMBER = 10**MAX_PADDING - 1
PATTERN_LENGTH = 60
TOKENS = ("{branch}", "{fy}", "{number}")
BILL_PREFIX = "bill."
_BILL_CODE = re.compile(r"^[A-Za-z0-9_-]{1,20}$")
_TOKEN = re.compile(r"\{[^{}]*\}")


@dataclass(frozen=True)
class SeriesDef:
    key: str
    label: str
    per_branch: bool  # one series per branch, else one for the organisation
    pattern: str  # the default format
    padding: int
    reset_rule: str  # never or financial_year


# Master PRD §11 Numbering: the series and their starting formats (the prefix is the branch code by
# default). The bill series are a family, one per bill category: see ``bill_series``.
SERIES: dict[str, SeriesDef] = {
    d.key: d
    for d in (
        SeriesDef("patient", "Patient number", True, "{branch}{number}", 5, "never"),
        # The OP number of a visit (F-06-T2; tech spec #44 opening a visit): per branch, never reset.
        SeriesDef("visit", "OP number", True, "OP{number}", 6, "never"),
        SeriesDef("receipt", "Receipt", True, "{branch}/RC/{fy}/{number}", 5, "financial_year"),
        SeriesDef("purchase", "Purchase entry", True, "{branch}/PE/{fy}/{number}", 5, "financial_year"),
        # F-14 (tech spec #86 decision 14): returns to suppliers and supplier payments, per branch.
        SeriesDef(
            "purchase_return", "Purchase return", True, "{branch}/PR/{fy}/{number}", 5, "financial_year"
        ),
        SeriesDef(
            "supplier_payment", "Supplier payment", True, "{branch}/SP/{fy}/{number}", 5, "financial_year"
        ),
        SeriesDef("item_code", "Item code", False, "IT{number}", 5, "never"),
        SeriesDef("employee_code", "Employee code", False, "EMP{number}", 4, "never"),
    )
}


class UnknownSeries(LookupError):
    """A series key that is not catalogued, a bill series not created yet, or a missing branch."""


def bill_series(category_code: str) -> SeriesDef:
    """The definition of the bill series of one bill category (F-04 creates it with
    ``ensure_series`` when the category is added; no category is written into code)."""
    if not _BILL_CODE.match(category_code):
        raise UnknownSeries(f"Invalid bill category code {category_code!r} for a number series")
    return SeriesDef(
        f"{BILL_PREFIX}{category_code}",
        f"Bill: {category_code}",
        True,
        f"{{branch}}/{category_code}/{{fy}}/{{number}}",
        5,
        "financial_year",
    )


def definition(key: str) -> SeriesDef:
    if key.startswith(BILL_PREFIX):
        return bill_series(key.removeprefix(BILL_PREFIX))
    try:
        return SERIES[key]
    except KeyError:
        raise UnknownSeries(f"Unknown number series {key!r}") from None


# --- Periods and formats --------------------------------------------------------------------------


def financial_year_label(at: datetime, time_zone: str, start_month: int) -> str:
    """The financial year of ``at`` in ``time_zone``: ``2026-27`` for a year starting in April
    2026, or ``2026`` when the year starts in January."""
    moment = at if at.tzinfo is not None else at.replace(tzinfo=UTC)
    local = moment.astimezone(ZoneInfo(time_zone))
    year = local.year if local.month >= start_month else local.year - 1
    if start_month == 1:
        return str(year)
    return f"{year}-{(year + 1) % 100:02d}"


def format_number(pattern: str, *, number: int, padding: int, branch_code: str, fy: str) -> str:
    return (
        pattern.replace("{branch}", branch_code)
        .replace("{fy}", fy)
        .replace("{number}", str(number).zfill(padding))
    )


@dataclass(frozen=True)
class _Place:
    branch: Branch | None
    time_zone: str
    start_month: int

    @property
    def branch_code(self) -> str:
        return self.branch.code if self.branch is not None else ""


def _place(db: Session, organisation_id: int, branch_id: int | None) -> _Place:
    branch: Branch | None = None
    if branch_id is not None:
        branch = db.get(Branch, branch_id)
        if branch is None or branch.organisation_id != organisation_id:
            raise UnknownSeries("The branch of this number series does not exist")
    time_zone = (
        branch.time_zone
        if branch is not None
        else str(get_setting("org.time_zone", organisation_id=organisation_id, db=db))
    )
    start_month = int(
        get_setting("numbering.financial_year_start_month", organisation_id=organisation_id, db=db)
    )
    return _Place(branch, time_zone, start_month)


def _period(reset_rule: str, fy: str) -> str:
    return fy if reset_rule == "financial_year" else ""


# --- Series rows ----------------------------------------------------------------------------------


def _target_branch(defn: SeriesDef, branch_id: int | None) -> int | None:
    if not defn.per_branch:
        return None  # one series for the organisation, whichever branch asks
    if branch_id is None:
        raise UnknownSeries(f"The number series {defn.key!r} is kept per branch: give the branch")
    return branch_id


def _find(db: Session, organisation_id: int, branch_id: int | None, key: str) -> NumberSeries | None:
    query = select(NumberSeries).where(
        NumberSeries.organisation_id == organisation_id, NumberSeries.key == key
    )
    query = query.where(
        NumberSeries.branch_id.is_(None) if branch_id is None else NumberSeries.branch_id == branch_id
    )
    return db.scalar(query)


def ensure_series(db: Session, *, organisation_id: int, branch_id: int | None, key: str) -> NumberSeries:
    """The series ``key`` of the organisation (or of the branch, for a per-branch series), created
    with its default format if it does not exist yet. Creating it twice gives the same row. Runs in
    the caller's transaction; the creation is audited by the session hook."""
    defn = definition(key)
    target = _target_branch(defn, branch_id)
    if target is not None:
        _place(db, organisation_id, target)  # the branch must belong to the organisation
    series = _find(db, organisation_id, target, key)
    if series is not None:
        return series
    series = NumberSeries(
        organisation_id=organisation_id,
        branch_id=target,
        key=key,
        pattern=defn.pattern,
        padding=defn.padding,
        reset_rule=defn.reset_rule,
    )
    try:
        with db.begin_nested():
            db.add(series)
    except IntegrityError:  # a parallel transaction created it first
        found = _find(db, organisation_id, target, key)
        if found is None:
            raise
        return found
    return series


def _existing_series(db: Session, organisation_id: int, branch_id: int | None, key: str) -> NumberSeries:
    defn = definition(key)
    if key.startswith(BILL_PREFIX):
        series = _find(db, organisation_id, _target_branch(defn, branch_id), key)
        if series is None:
            raise UnknownSeries(f"The number series {key!r} has not been created (add its bill category)")
        return series
    return ensure_series(db, organisation_id=organisation_id, branch_id=branch_id, key=key)


def _ensure_counter(db: Session, series: NumberSeries, period: str) -> None:
    db.execute(
        insert(NumberSeriesCounter)
        .values(organisation_id=series.organisation_id, series_id=series.id, period=period, last_number=0)
        .on_conflict_do_nothing(index_elements=["series_id", "period"])
    )


def next_number(
    db: Session,
    *,
    organisation_id: int,
    branch_id: int | None,
    key: str,
    at: datetime | None = None,
) -> str:
    """Take the next number of series ``key`` for a record saved in the same transaction.

    ``at`` is the moment of the record (now by default); it decides the financial year, in the
    branch's time zone (the organisation's for an organisation-wide series). A rolled-back save
    releases its number; a parallel save of the same series waits for this one to finish.
    """
    series = _existing_series(db, organisation_id, branch_id, key)
    place = _place(db, organisation_id, series.branch_id)
    fy = financial_year_label(at or datetime.now(UTC), place.time_zone, place.start_month)
    # The series was read before waiting for the counter: a change of its reset rule may have
    # committed meanwhile (Verify O3, inv#17). After the counter lock the series row is re-read
    # under FOR SHARE (counter first, then series, the order update_series also keeps: FOR SHARE
    # waits for its FOR NO KEY UPDATE). If the counter is no longer the series' own, the attempt
    # is undone and repeated on the right counter, so no number comes from a stale period.
    for _ in range(ISSUE_ATTEMPTS):
        period = _period(series.reset_rule, fy)
        attempt = db.begin_nested()
        _ensure_counter(db, series, period)
        number = db.execute(
            update(NumberSeriesCounter)
            .where(NumberSeriesCounter.series_id == series.id, NumberSeriesCounter.period == period)
            .values(last_number=NumberSeriesCounter.last_number + 1, updated_at=func.now())
            .returning(NumberSeriesCounter.last_number)
        ).scalar_one()
        db.execute(
            select(NumberSeries)
            .where(NumberSeries.id == series.id)
            .with_for_update(read=True)
            .execution_options(populate_existing=True)
        ).scalar_one()
        if _period(series.reset_rule, fy) == period:
            attempt.commit()
            return format_number(
                series.pattern, number=number, padding=series.padding, branch_code=place.branch_code, fy=fy
            )
        attempt.rollback()  # the number taken from the old period's counter is given back
        db.refresh(series)
    raise Conflict(
        "The number series is being changed. Save again in a moment.", code="number_series_changed"
    )


def _last_number(db: Session, series_id: int | None, period: str) -> int:
    if series_id is None:
        return 0
    value = db.scalar(
        select(NumberSeriesCounter.last_number).where(
            NumberSeriesCounter.series_id == series_id, NumberSeriesCounter.period == period
        )
    )
    return int(value or 0)


# --- Administration (Admin › Settings › Numbering) ------------------------------------------------


def _invalid(message: str, field: str) -> AppError:
    return AppError(message, code="number_series_invalid", status_code=422, field=field)


def check_format(defn: SeriesDef, pattern: str, padding: int, reset_rule: str) -> None:
    if reset_rule not in RESET_RULES:
        raise _invalid("The reset rule must be never or financial_year.", "reset_rule")
    if not 0 <= padding <= MAX_PADDING:
        raise _invalid(f"Padding must be between 0 and {MAX_PADDING} digits.", "padding")
    if not pattern or len(pattern) > PATTERN_LENGTH:
        raise _invalid(f"The format must have 1 to {PATTERN_LENGTH} characters.", "pattern")
    tokens = _TOKEN.findall(pattern)
    rest = _TOKEN.sub("", pattern)
    if any(t not in TOKENS for t in tokens) or "{" in rest or "}" in rest:
        raise _invalid("The format may use only {branch}, {fy} and {number}.", "pattern")
    if tokens.count("{number}") != 1:
        raise _invalid("The format must show {number} exactly once.", "pattern")
    if "{branch}" in tokens and not defn.per_branch:
        raise _invalid("An organisation-wide series has no branch code.", "pattern")
    if reset_rule == "financial_year" and "{fy}" not in tokens:
        raise _invalid("A series that restarts every financial year must show {fy}.", "pattern")


def _visible_branches(db: Session, actor: Actor) -> list[Branch]:
    query = select(Branch).where(Branch.organisation_id == actor.organisation_id, Branch.is_active.is_(True))
    if not actor.all_branches:
        query = query.where(Branch.id.in_(actor.branch_ids))
    return list(db.scalars(query.order_by(Branch.code, Branch.id)))


def _check_branch(db: Session, actor: Actor, branch_id: int) -> None:
    ensure_visible(db.get(Branch, branch_id), actor)
    if not actor.can_see_branch(branch_id):  # a branch row has no branch_id of its own
        raise NotFound("Record not found.")


def _entry(
    db: Session,
    organisation_id: int,
    defn: SeriesDef,
    series: NumberSeries | None,
    branch: Branch | None,
    now: datetime,
) -> dict[str, Any]:
    """One series as the Numbering tab shows it (the catalogue default when not created yet)."""
    place = _place(db, organisation_id, branch.id if branch is not None else None)
    pattern = series.pattern if series is not None else defn.pattern
    padding = series.padding if series is not None else defn.padding
    reset_rule = series.reset_rule if series is not None else defn.reset_rule
    fy = financial_year_label(now, place.time_zone, place.start_month)
    period = _period(reset_rule, fy)
    following = _last_number(db, series.id if series is not None else None, period) + 1
    return {
        "id": series.id if series is not None else None,
        "key": defn.key,
        "label": defn.label,
        "branch_id": branch.id if branch is not None else None,
        "branch_code": branch.code if branch is not None else None,
        "pattern": pattern,
        "padding": padding,
        "reset_rule": reset_rule,
        "period": period,
        "next_number": following,
        "preview": format_number(
            pattern, number=following, padding=padding, branch_code=place.branch_code, fy=fy
        ),
        "version": series.version if series is not None else None,
    }


def list_series(db: Session, actor: Actor, *, at: datetime | None = None) -> list[dict[str, Any]]:
    """Every catalogued series of the organisation and of each branch the actor can see, created
    or not, and every bill series created, with the next number of the current period."""
    now = at or datetime.now(UTC)
    org = actor.organisation_id
    branches = _visible_branches(db, actor)
    rows = list(db.scalars(select(NumberSeries).where(NumberSeries.organisation_id == org)))
    by_place = {(r.branch_id, r.key): r for r in rows}
    entries: list[dict[str, Any]] = []
    for defn in SERIES.values():
        if defn.per_branch:
            entries.extend(_entry(db, org, defn, by_place.get((b.id, defn.key)), b, now) for b in branches)
        else:
            entries.append(_entry(db, org, defn, by_place.get((None, defn.key)), None, now))
    branch_by_id = {b.id: b for b in branches}
    for series in sorted(rows, key=lambda r: (r.key, r.branch_id or 0)):
        branch = branch_by_id.get(series.branch_id) if series.branch_id is not None else None
        if series.key.startswith(BILL_PREFIX) and branch is not None:
            entries.append(_entry(db, org, definition(series.key), series, branch, now))
    return entries


def _unknown() -> NotFound:
    return NotFound("This number series does not exist.", code="number_series_unknown")


def _stale() -> Conflict:
    return Conflict(
        "This number series was changed by someone else. Reload it and try again.", code="stale_record"
    )


def _lock_counter(db: Session, series: NumberSeries, period: str) -> int:
    """The last number of the period, with the counter row locked until the transaction ends, so
    no number is issued between this check and the change."""
    _ensure_counter(db, series, period)
    return int(
        db.execute(
            select(NumberSeriesCounter.last_number)
            .where(NumberSeriesCounter.series_id == series.id, NumberSeriesCounter.period == period)
            .with_for_update()
        ).scalar_one()
    )


def _lock_series(db: Session, series: NumberSeries) -> None:
    """Lock the series row until the transaction ends and load its committed state."""
    db.execute(
        select(NumberSeries)
        .where(NumberSeries.id == series.id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    ).scalar_one()


def _set_last(db: Session, series: NumberSeries, period: str, last_number: int) -> None:
    db.execute(
        update(NumberSeriesCounter)
        .where(NumberSeriesCounter.series_id == series.id, NumberSeriesCounter.period == period)
        .values(last_number=last_number, updated_at=func.now())
    )


def _create_series(
    db: Session,
    organisation_id: int,
    branch_id: int | None,
    key: str,
    pattern: str,
    padding: int,
    reset_rule: str,
) -> tuple[NumberSeries, bool]:
    """Create the series with the format of a first save; ``(series, True)`` when created here. When
    a parallel first save created it first, ``(its row, False)``: the caller then checks the save
    against that row like any other first save over an existing series (Verify R2)."""
    series = NumberSeries(
        organisation_id=organisation_id,
        branch_id=branch_id,
        key=key,
        pattern=pattern,
        padding=padding,
        reset_rule=reset_rule,
    )
    try:
        with db.begin_nested():
            db.add(series)
    except IntegrityError:  # a parallel transaction created it first
        found = _find(db, organisation_id, branch_id, key)
        if found is None:
            raise
        return found, False
    return series, True


def update_series(
    db: Session,
    actor: Actor,
    *,
    branch_id: int | None,
    key: str,
    pattern: str,
    padding: int,
    reset_rule: str,
    next_number: int | None,
    version: int | None,
    at: datetime | None = None,
) -> dict[str, Any]:
    """Create or edit a series: its format applies to numbers issued afterwards; its next number
    may be raised, never lowered (422 ``number_cannot_be_lowered``, nothing changed). ``version``
    is the copy the screen loaded, null when the series was not created yet; repeating a first
    save changes nothing (inv#11). Edits are audited by the session hook, a raise by a
    ``number_series_raised`` event (inv#6). The caller commits."""
    try:
        defn = definition(key)
    except UnknownSeries:
        raise _unknown() from None
    if defn.per_branch and branch_id is None:
        raise _invalid("Choose the branch of this series.", "branch_id")
    if not defn.per_branch and branch_id is not None:
        raise _invalid("This series is kept for the whole organisation.", "branch_id")
    if branch_id is not None:
        _check_branch(db, actor, branch_id)
    org = actor.organisation_id
    series = _find(db, org, branch_id, key)
    if series is None and key.startswith(BILL_PREFIX):
        raise _unknown()  # created with its bill category (F-04)
    check_format(defn, pattern, padding, reset_rule)
    if next_number is not None and not 1 <= next_number <= MAX_NEXT_NUMBER:
        raise _invalid(f"The next number must be between 1 and {MAX_NEXT_NUMBER}.", "next_number")

    now = at or datetime.now(UTC)
    place = _place(db, org, branch_id)
    fy = financial_year_label(now, place.time_zone, place.start_month)
    period = _period(reset_rule, fy)

    created = False
    if series is None:
        if version is not None:
            raise _stale()
        series, created = _create_series(db, org, branch_id, key, pattern, padding, reset_rule)

    if created:
        last = 0
    else:
        # A new reset rule continues after the numbers already issued under the old one. Both
        # counters are locked in one order (by period key), so two changes switching the rule in
        # opposite directions wait for each other instead of deadlocking (Verify R4).
        locked = sorted({period, _period(series.reset_rule, fy)})
        last = max(_lock_counter(db, series, p) for p in locked)
        # Then the series row, re-read: a change committed while this one waited for the counters
        # is seen, so the checks below use the series as it is now (Verify N1). FOR NO KEY UPDATE
        # does not block the key-share lock a new counter row takes on its series.
        _lock_series(db, series)
        if _period(series.reset_rule, fy) not in locked:
            raise _stale()  # its reset rule changed meanwhile: the counters locked are not its own
    same_format = (series.pattern, series.padding, series.reset_rule) == (pattern, padding, reset_rule)
    if not created:
        if version is None:
            if not same_format or (next_number is not None and next_number != last + 1):
                raise _stale()  # a "first save" over a series someone else created
        else:
            check_version(series, version)
    current_next = last + 1
    if next_number is not None and next_number < current_next:
        raise AppError(
            f"The next number cannot be lowered below {current_next}.",
            code="number_cannot_be_lowered",
            status_code=422,
            field="next_number",
        )

    if not same_format:
        series.pattern, series.padding, series.reset_rule = pattern, padding, reset_rule
        db.flush()

    target_last = last if next_number is None else next_number - 1
    _ensure_counter(db, series, period)
    if target_last != _last_number(db, series.id, period):
        _set_last(db, series, period, target_last)
    if next_number is not None and next_number > current_next:
        record_event(
            db,
            "number_series_raised",
            organisation_id=org,
            user_id=actor.user_id,
            branch_id=branch_id,
            table_name="number_series",
            record_id=series.id,
            ip_address=actor.ip_address,
            after={
                "key": key,
                "branch_id": branch_id,
                "period": period,
                "old_next_number": current_next,
                "new_next_number": next_number,
            },
        )
        db.flush()
    return _entry(db, org, defn, series, db.get(Branch, branch_id) if branch_id is not None else None, now)


# --- Last numbers loaded by the migration (F-05-T3) -----------------------------------------------


def load_last_number(
    db: Session,
    *,
    organisation_id: int,
    branch_id: int | None,
    key: str,
    period: str,
    last_number: int,
) -> str:
    """Load the current application's last number of a series (F-05; A.1 9.13.2; tech spec #36
    §Architecture). The series is created as ``ensure_series`` does (a bill series too: the
    migration loads the bill categories first), and its counter for ``period`` (the financial-year
    label; a series that never restarts has one counter, ``""``, whatever is given) is raised to
    ``last_number``, never lowered: new numbers continue after it. No route; the ``migrate``
    command's operator was checked. A raise is audited by a ``number_series_loaded`` event (the
    counter is written by a statement the session hook does not see). Returns ``raised``,
    ``unchanged`` or ``kept`` (the counter is already higher)."""
    if isinstance(last_number, bool) or not isinstance(last_number, int):
        raise _invalid("The last number must be a whole number.", "last_number")
    if not 0 <= last_number < MAX_NEXT_NUMBER:
        raise _invalid(f"The last number must be between 0 and {MAX_NEXT_NUMBER - 1}.", "last_number")
    series = ensure_series(db, organisation_id=organisation_id, branch_id=branch_id, key=key)
    db.flush()
    if series.reset_rule == "financial_year" and not period:
        raise _invalid("A series that restarts every financial year needs the period.", "period")
    period = _period(series.reset_rule, period)
    current = _lock_counter(db, series, period)
    if last_number == current:
        return "unchanged"
    if last_number < current:
        return "kept"
    _set_last(db, series, period, last_number)
    record_event(
        db,
        "number_series_loaded",
        organisation_id=organisation_id,
        branch_id=series.branch_id,
        table_name="number_series",
        record_id=series.id,
        after={
            "key": key,
            "branch_id": series.branch_id,
            "period": period,
            "old_last": current,
            "new_last": last_number,
        },
    )
    db.flush()
    return "raised"
