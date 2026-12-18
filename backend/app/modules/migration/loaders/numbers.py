"""Last numbers of the number series (A.1 9.13.2; F-05-T04; PRD #36 req. 5; tech spec #36
§Architecture, masters table).

Each ``Tbl_Codes`` row (counter name, last value, branch) goes into an F-03 counter through
``load_last_number``, which never lowers a counter, so numbering continues after the current
application's:

- ``PatientId`` -> ``patient``; ``TransId`` -> ``receipt``; ``PurchaseCode`` -> ``purchase``;
  ``PharItemCode`` -> ``item_code``; ``EmpId`` -> ``employee_code``;
- ``BillNo...`` -> the bill series ``bill.<code>`` of the category the ``bill_series`` value map
  gives; a counter not mapped yet is listed (``bill_series_unmapped``) and loaded by a later run
  once the clinic maps it;
- the counters of master codes are not needed (the new system makes its own keys): they stay in
  ``legacy_record`` (counted ``counter_archived``); any other counter is listed.

A row whose branch has no branch in the new system (the legacy branches 2 and 3) is listed
(``legacy_branch_not_loaded``) and loaded only once a branch with that legacy key exists. The
financial-year period of the yearly series is ``tbl_Hospital.billyearprefix``; a prefix that is not
a financial-year label is listed and the current year is used, and a prefix that differs from the
current financial year is listed (``derived_difference``).
"""

import re
from datetime import UTC, datetime

from app.core.errors import AppError
from app.modules.masters.models.lists import BillCategory
from app.modules.migration import convert
from app.modules.migration.engine import RunContext, Section
from app.modules.migration.loaders.common import (
    HOSPITAL,
    branch_of,
    converted,
    first_key,
    read_rows,
    time_zone,
)
from app.modules.migration.loaders.lists import BILL_COUNTER_PREFIX
from app.modules.migration.value_maps import normalise, resolve_value
from app.modules.settings.numbering import BILL_PREFIX, UnknownSeries, financial_year_label, load_last_number
from app.modules.settings.service import get_setting

CODES = "Tbl_Codes"
# Tbl_Codes counter (normalised) -> F-03 series key (Master PRD A.1 9.13.2).
SERIES_OF: dict[str, str] = {
    "patientid": "patient",
    "transid": "receipt",
    "purchasecode": "purchase",
    "pharitemcode": "item_code",
    "empid": "employee_code",
}
MASTER_COUNTERS = frozenset(
    {
        "brandcode",
        "uomcode",
        "placecode",
        "statecode",
        "countrycode",
        "tradingcategorycode",
        "tradingsuppliercode",
        "stockcode",
        "ledgertypeid",
    }
)
_LONG_FY = re.compile(r"^(\d{4})-(\d{2})$")
_SHORT_FY = re.compile(r"^(\d{2})-(\d{2})$")
_YEAR = re.compile(r"^(\d{4})$")


def _label(prefix: str | None, start_month: int) -> str | None:
    """A financial-year label (``2026-27``, or ``2026`` for a year from January) from the source's
    prefix (``2026-27`` or ``26-27``), or None when it is not one."""
    text = (prefix or "").strip()
    if start_month == 1:
        found = _YEAR.match(text)
        return found.group(1) if found else None
    long, short = _LONG_FY.match(text), _SHORT_FY.match(text)
    if long:
        first, second = int(long.group(1)), int(long.group(2))
    elif short:
        first, second = 2000 + int(short.group(1)), int(short.group(2))
    else:
        return None
    return f"{first}-{second:02d}" if (first + 1) % 100 == second else None


def _period(ctx: RunContext) -> str:
    start_month = int(
        get_setting("numbering.financial_year_start_month", organisation_id=ctx.organisation_id, db=ctx.db)
    )
    current = financial_year_label(datetime.now(UTC), time_zone(ctx), start_month)
    key = first_key(ctx, HOSPITAL)
    if key is None:
        return current
    row = dict(read_rows(ctx, HOSPITAL))[key]
    label = _label(convert.text(row.get("billyearprefix")), start_month)
    if label is None:
        ctx.issue(
            HOSPITAL, key, "unparsed_period", field="billyearprefix", target_table="number_series_counter"
        )
        return current
    if label != current:
        ctx.issue(
            HOSPITAL, key, "derived_difference", field="billyearprefix", target_table="number_series_counter"
        )
    return label


def _series_key(ctx: RunContext, key: str, name: str) -> str | None:
    if name.startswith(BILL_COUNTER_PREFIX):
        category_id = resolve_value(ctx, "bill_series", name)
        category = ctx.db.get(BillCategory, category_id) if category_id is not None else None
        if category is None:
            ctx.issue(CODES, key, "bill_series_unmapped", field="key", target_table="number_series")
            return None
        return f"{BILL_PREFIX}{category.code}"
    series = SERIES_OF.get(name)
    if series is None:
        ctx.issue(CODES, key, "unknown_counter", field="key", target_table="number_series")
    return series


def load_numbers(ctx: RunContext) -> None:
    rows = list(read_rows(ctx, CODES))
    if not rows:
        return
    period = _period(ctx)
    for key, row in rows:
        name = normalise(row.get("ruby_codename")).replace(" ", "")
        if name in MASTER_COUNTERS:
            ctx.count(CODES, "counter_archived")
            continue
        series = _series_key(ctx, key, name)
        if series is None:
            continue
        branch_id = branch_of(ctx, row.get("branchid"))
        if branch_id is None:
            ctx.issue(CODES, key, "legacy_branch_not_loaded", field="branch_id", target_table="number_series")
            continue
        last = converted(ctx, CODES, key, "last_number", convert.whole, row.get("ruby_codevalue"))
        if last is None:
            continue
        try:
            outcome = load_last_number(
                ctx.db,
                organisation_id=ctx.organisation_id,
                branch_id=branch_id,
                key=series,
                period=period,
                last_number=last,
            )
        except AppError as exc:
            ctx.issue(CODES, key, exc.code, field="last_number", target_table="number_series_counter")
            continue
        except UnknownSeries:
            ctx.issue(CODES, key, "unknown_series", field="key", target_table="number_series")
            continue
        ctx.count(CODES, f"counter_{outcome}")
        if outcome == "raised":
            ctx.masters_changed = True


SECTION = Section("number series", load_numbers)
