"""Treatments, their rates and categories (A.1 9.13.6; F-05-T04; PRD #36 req. 5; REQ-MIG-002,
REQ-MIG-106; DM-Q-04; tech spec #36 §Architecture, masters table).

- ``tbl_Treatment``: the treatment master, the code kept as ``tid``. ``type`` (Medical or Cosmetic)
  is the clinical type and names the tax rate of that type (9.13.7); it is not the category.
- The category is an added field set from the ``treatment_category`` value map (proposed by
  keyword, reviewed by the clinic). The category a run set is recorded in ``migration_map``
  (``CATEGORY_SET``), so a later run applies a changed map to a treatment whose category is still
  the run's, and never overwrites a category the clinic set on Admin › Masters (review #40 F1). A
  new treatment takes its category's defaults (F-04 ``prepare``); a later change of category by
  the map changes the category only, not the consent and photo fields already on the treatment.
- ``tcost`` is the current rate, effective from the run date. Rates are added, never edited: a
  repeat run whose source rate differs from the rate in force adds a rate from the run date. A rate
  a run created the same day is corrected instead; a rate the clinic added that day is left as it
  is and listed (``rate_conflict``). The rates a run creates are recorded in ``migration_map``.
- Deleted treatments: treatments no longer in ``tbl_Treatment`` but named on old procedure lines
  (``Tbl_OPTreatment``) are created inactive from the distinct ``tid``, ``tname``, ``type``,
  ``hsncode`` and ``rate`` of those lines (the most frequent combination per treatment), so the
  history (F-22) links to them. Only those columns are read, as distinct values with counts.
"""

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import select

from app.modules.masters.billing import local_today
from app.modules.masters.framework import FieldDef, _Invalid, coerce
from app.modules.masters.models.billing import TaxRate
from app.modules.masters.models.treatments import CLINICAL_TYPES, ProcedureMaster, ProcedureRate
from app.modules.masters.treatments import rate_on
from app.modules.migration import convert
from app.modules.migration.engine import (
    LEGACY_SOURCE,
    RunContext,
    Section,
    ensure_legacy_master,
    resolve,
    upsert_by_legacy,
)
from app.modules.migration.loaders.common import (
    active_values,
    converted,
    current_of,
    read_rows,
    validated,
)
from app.modules.migration.models import MigrationMap
from app.modules.migration.value_maps import check_readable, normalise, resolve_value

TREATMENT = "tbl_Treatment"
LINES = "Tbl_OPTreatment"
LINE_COLUMNS = ("tid", "tname", "type", "hsncode", "rate")
# migration_map rows recording the category a run set on each treatment (legacy key: tid).
CATEGORY_SET = "tbl_Treatment#category"
# migration_map rows recording each rate a later run added (legacy key: the rate's id), so only a
# rate the migration created is ever corrected in place.
RATE_ADDED = "tbl_Treatment#rate"
_AMOUNT = FieldDef("amount", "Amount", "money", required=True, minimum=Decimal(0))


def _tax_rates(ctx: RunContext) -> dict[str, int]:
    """Normalised tax-rate name -> id: a treatment's type names its tax rate (cess types left out)."""
    found: dict[str, int] = {}
    for rate in ctx.db.scalars(
        select(TaxRate)
        .where(TaxRate.organisation_id == ctx.organisation_id, TaxRate.is_cess.is_(False))
        .order_by(TaxRate.is_active.desc(), TaxRate.id)
    ):
        found.setdefault(normalise(rate.name), rate.id)
    return found


def _amount(ctx: RunContext, table: str, key: str, value: Any) -> Decimal | None:
    found = converted(ctx, table, key, "amount", convert.decimal, value)
    if found is None:
        return None
    try:
        amount: Decimal | None = coerce(_AMOUNT, found)
    except _Invalid as exc:
        ctx.issue(table, key, exc.code, field="amount", target_table="procedure_rate")
        return None
    return amount


def _data(
    ctx: RunContext, table: str, key: str, row: dict[str, Any], taxes: dict[str, int]
) -> dict[str, Any]:
    kind = normalise(row.get("type"))
    tax_rate_id = taxes.get(kind)
    if tax_rate_id is None and kind:
        ctx.issue(table, key, "unknown_reference", field="tax_rate_id", target_table="procedure_master")
    duration = converted(ctx, table, key, "duration_minutes", convert.whole, row.get("duration"))
    return {
        "code": str(key),
        "name": convert.text(row.get("tname")),
        "clinical_type": kind or None,
        "tax_rate_id": tax_rate_id,
        "hsn_sac": convert.text(row.get("hsncode")),
        "duration_minutes": None if duration == 0 else duration,  # 0 in the source: not set
    }


def _set_by_run(ctx: RunContext, key: str) -> MigrationMap | None:
    return ctx.db.scalar(
        select(MigrationMap).where(
            MigrationMap.organisation_id == ctx.organisation_id,
            MigrationMap.legacy_source == LEGACY_SOURCE,
            MigrationMap.legacy_table == CATEGORY_SET,
            MigrationMap.legacy_key == key,
            MigrationMap.target_table == "treatment_category",
        )
    )


def _category(ctx: RunContext, key: str, row: dict[str, Any], current: Any) -> int | None:
    """The category to set from the ``treatment_category`` map, or None to leave it. The map's
    target is applied to a new treatment, to one with no category that no run categorised, and to
    one whose category is still the one a run set (so a change the clinic makes to the map on the
    review reaches the treatment). A category the clinic set on Admin › Masters (different from the
    one a run set, or set where no run set one) is never overwritten."""
    target = resolve_value(ctx, "treatment_category", row.get("tname"))
    if target is None or current is None:
        return target
    recorded = _set_by_run(ctx, key)
    if recorded is None:
        return target if current.treatment_category_id is None else None
    if current.treatment_category_id != recorded.target_id:
        return None
    return target if target != current.treatment_category_id else None


def _record_category(ctx: RunContext, key: str, category_id: int) -> None:
    """Remember which category this run set (``migration_map``, legacy table ``CATEGORY_SET``)."""
    recorded = _set_by_run(ctx, key)
    if recorded is None:
        ctx.db.add(
            MigrationMap(
                organisation_id=ctx.organisation_id,
                legacy_source=LEGACY_SOURCE,
                legacy_table=CATEGORY_SET,
                legacy_key=key,
                target_table="treatment_category",
                target_id=category_id,
                first_run_id=ctx.run.id,
                last_run_id=ctx.run.id,
            )
        )
    elif recorded.target_id != category_id:
        recorded.target_id, recorded.last_run_id = category_id, ctx.run.id
    ctx.db.flush()


def _load_rate(ctx: RunContext, key: str, procedure_id: int, amount: Decimal, today: date) -> None:
    db = ctx.db
    in_force = rate_on(db, procedure_id, today)
    if in_force is not None and in_force.amount == amount:
        ctx.count(TREATMENT, "rate_unchanged")
        return
    if resolve(ctx, TREATMENT, key, "procedure_rate") is None:
        upsert_by_legacy(
            ctx,
            ProcedureRate,
            TREATMENT,
            key,
            {"procedure_master_id": procedure_id, "amount": amount, "effective_from": today},
        )
        return
    same_day = in_force if in_force is not None and in_force.effective_from == today else None
    if same_day is not None and not _made_by_migration(ctx, same_day.id):
        # A rate the clinic added today: rates are added, never edited, and this one is not the
        # migration's, so it is left as it is and listed (review #40 F2).
        ctx.issue(TREATMENT, key, "rate_conflict", target_table="procedure_rate", target_id=same_day.id)
        return
    if same_day is not None:
        same_day.amount = amount
        ctx.count(TREATMENT, "rate_corrected")
    else:
        rate = ProcedureRate(
            organisation_id=ctx.organisation_id,
            procedure_master_id=procedure_id,
            amount=amount,
            effective_from=today,
            is_active=True,
        )
        db.add(rate)
        db.flush()
        db.add(
            MigrationMap(
                organisation_id=ctx.organisation_id,
                legacy_source=LEGACY_SOURCE,
                legacy_table=RATE_ADDED,
                legacy_key=str(rate.id),
                target_table="procedure_rate",
                target_id=rate.id,
                first_run_id=ctx.run.id,
                last_run_id=ctx.run.id,
            )
        )
        ctx.count(TREATMENT, "rate_added")
    db.flush()
    ctx.masters_changed = True


def _made_by_migration(ctx: RunContext, rate_id: int) -> bool:
    """The rate is one a run created: the first rate of a source row, or one added by a later run
    (``RATE_ADDED``); both are recorded in ``migration_map``."""
    return (
        ctx.db.scalar(
            select(MigrationMap.id)
            .where(
                MigrationMap.organisation_id == ctx.organisation_id,
                MigrationMap.target_table == "procedure_rate",
                MigrationMap.target_id == rate_id,
            )
            .limit(1)
        )
        is not None
    )


def load_treatments(ctx: RunContext) -> None:
    today, taxes = local_today(ctx.db, ctx.organisation_id), _tax_rates(ctx)
    fallbacks = {"clinical_type": CLINICAL_TYPES[0]}
    for key, row in read_rows(ctx, TREATMENT):
        data = _data(ctx, TREATMENT, key, row, taxes)
        current = current_of(ctx, ProcedureMaster, TREATMENT, key)
        category = _category(ctx, key, row, current)
        if category is not None:
            data["treatment_category_id"] = category
        values, ok = validated(
            ctx, "treatments", data, current=current, table=TREATMENT, key=key, fallbacks=fallbacks
        )
        amount = _amount(ctx, TREATMENT, key, row.get("tcost"))
        if amount is None:
            ok = False
        treatment, _ = upsert_by_legacy(
            ctx, ProcedureMaster, TREATMENT, key, {**values, **active_values(current, ok)}
        )
        if category is not None and treatment.treatment_category_id == category:
            _record_category(ctx, key, category)
        if amount is not None:
            _load_rate(ctx, key, treatment.id, amount, today)
    _load_deleted(ctx, today, taxes, fallbacks)


def _load_deleted(ctx: RunContext, today: date, taxes: dict[str, int], fallbacks: dict[str, Any]) -> None:
    present = {t.lower(): t for t in ctx.reader.tables()}
    table = present.get(LINES.lower())
    if table is None:
        return
    columns = {c.lower(): c for c in ctx.reader.columns(table)}
    missing = [c for c in LINE_COLUMNS if c not in columns]
    if missing:
        for column in missing:
            ctx.issue(LINES, None, "source_column_missing", field=column)
        return
    check_readable(LINES, *LINE_COLUMNS)
    best: dict[str, tuple[int, dict[str, Any]]] = {}
    for line, count in ctx.reader.distinct_rows(table, [columns[c] for c in LINE_COLUMNS]):
        row = {k.lower(): v for k, v in line.items()}
        tid = convert.text(row.get("tid"))
        if tid is None or tid == "0" or len(tid) > 64:
            continue
        if tid not in best or count > best[tid][0]:
            best[tid] = (count, row)
    for tid, (_, row) in sorted(best.items()):
        if resolve(ctx, TREATMENT, tid, "procedure_master") is not None:
            continue  # a treatment of tbl_Treatment, or one built by an earlier run
        data = _data(ctx, LINES, tid, row, taxes)
        values, _ = validated(
            ctx, "treatments", data, current=None, table=LINES, key=tid, fallbacks=fallbacks
        )
        treatment = ensure_legacy_master(ctx, ProcedureMaster, TREATMENT, tid, values)
        amount = _amount(ctx, LINES, tid, row.get("rate"))
        if amount is not None:
            _load_rate(ctx, tid, treatment.id, amount, today)


SECTION = Section("treatments", load_treatments)
