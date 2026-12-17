"""Treatments: category defaults, effective-dated rates and required details (F-04-T3; Master PRD
F-04-T02; PRD #25 req. 3; tech spec #25 §Architecture req. 3, Open architecture decision 4).

- A new treatment takes its category's default sessions, consent and photos flags for each of them
  it was not given.
- Rates are added with an effective date and never edited. ``rate_on`` gives the active rate with
  the latest date on or before a day. A rate cannot be dated before today (that would change the
  rate that was in force on a past day); a rate dated after today may be withdrawn (a typing
  mistake), a rate dated today or earlier is in force and may not (409 ``rate_in_use``). Bills
  store the amount they used (F-11), so no saved bill changes (inv#10).
- Required details are replaced as a set with the treatment's ``version``: an item sent with its id
  updates that row, a row left out is deactivated (never deleted), an item without an id is added.

Permissions and scoping as the generic service: the treatment master's read or write rule (403),
the treatment of the actor's organisation (404). Every write is audited by the session hook (inv#6).
"""

from collections.abc import Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, NotFound
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.core.versioning import check_version
from app.modules.masters.billing import local_today
from app.modules.masters.framework import ID_MAX, ID_MIN, FieldDef, _Invalid, coerce, output, whole_number
from app.modules.masters.models.treatments import (
    DETAIL_TYPES,
    ProcedureRate,
    ProcedureRequirement,
    TreatmentCategory,
)

KEY = "treatments"
CATEGORY_DEFAULTS = ("default_sessions", "consent_required", "photos_required")
_AMOUNT = FieldDef("amount", "Amount", "money", required=True, minimum=Decimal(0))
_LABEL = FieldDef("label", "Label", "text", required=True)
_ORDER = FieldDef("sort_order", "Order", "int", minimum=0, maximum=9999)


def _invalid(message: str, code: str, field: str | None) -> AppError:
    return AppError(message, code=code, status_code=422, field=field)


def _treatment(db: Session, actor: Actor, treatment_id: int, *, write: bool) -> Any:
    from app.modules.masters import service

    return service.fetch_for(db, actor, KEY, treatment_id, write=write)


def _moved(record: Any) -> None:
    """Move the treatment's version: a form holding the old one is now outdated."""
    record.updated_at = datetime.now(UTC)


# --- Category defaults ----------------------------------------------------------------------------


def prepare_treatment(db: Session, actor: Actor, data: dict[str, Any]) -> None:
    """Fill a new treatment's missing defaults from its category (the reference itself is checked
    afterwards like any other)."""
    try:  # the one bounded id parse; an invalid id is refused afterwards by validate_row
        raw = whole_number(data.get("treatment_category_id"))
    except _Invalid:
        return
    if not ID_MIN <= raw <= ID_MAX:
        return
    query = select(TreatmentCategory).where(TreatmentCategory.id == raw)
    category = db.scalar(scoped(query, TreatmentCategory, actor))
    if category is None:
        return
    for name in CATEGORY_DEFAULTS:
        if data.get(name) is None:
            data[name] = getattr(category, name)


# --- Rates ----------------------------------------------------------------------------------------


def rate_on(db: Session, procedure_id: int, on_date: date) -> ProcedureRate | None:
    """The rate in force on ``on_date``: the active rate with the latest date on or before it."""
    query = (
        select(ProcedureRate)
        .where(
            ProcedureRate.procedure_master_id == procedure_id,
            ProcedureRate.is_active.is_(True),
            ProcedureRate.effective_from <= on_date,
        )
        .order_by(ProcedureRate.effective_from.desc())
        .limit(1)
    )
    return db.scalar(query)


def _rate_out(rate: ProcedureRate, today: date) -> dict[str, Any]:
    return {
        "id": rate.id,
        "version": rate.version,
        "amount": output(rate.amount),
        "effective_from": rate.effective_from.isoformat(),
        "is_active": rate.is_active,
        "may_withdraw": rate.is_active and rate.effective_from > today,
    }


def list_rates(db: Session, actor: Actor, treatment_id: int) -> dict[str, Any]:
    """The rate history, newest date first, and the rate in force today."""
    treatment = _treatment(db, actor, treatment_id, write=False)
    today = local_today(db, actor.organisation_id)
    rates: Sequence[ProcedureRate] = db.scalars(
        select(ProcedureRate)
        .where(ProcedureRate.procedure_master_id == treatment.id)
        .order_by(ProcedureRate.effective_from.desc(), ProcedureRate.id.desc())
    ).all()
    current = rate_on(db, treatment.id, today)
    return {
        "items": [_rate_out(r, today) for r in rates],
        "current": None if current is None else _rate_out(current, today),
    }


def add_rate(
    db: Session, actor: Actor, treatment_id: int, amount: Any, effective_from: date
) -> dict[str, Any]:
    treatment = _treatment(db, actor, treatment_id, write=True)
    try:
        value = coerce(_AMOUNT, amount)
    except _Invalid as exc:
        raise _invalid(exc.message, exc.code, "amount") from None
    if value is None:
        raise _invalid("Amount is required.", "required", "amount")
    today = local_today(db, actor.organisation_id)
    if effective_from < today:
        raise _invalid(
            "A new rate starts today or later: the rate of a past day cannot change.",
            "rate_in_past",
            "effective_from",
        )
    taken = db.scalar(
        select(ProcedureRate.id).where(
            ProcedureRate.procedure_master_id == treatment.id,
            ProcedureRate.effective_from == effective_from,
            ProcedureRate.is_active.is_(True),
        )
    )
    message = "This treatment already has a rate from this date."
    if taken is not None:
        raise Conflict(message, code="duplicate_rate", field="effective_from")
    rate = ProcedureRate(
        organisation_id=actor.organisation_id,
        procedure_master_id=treatment.id,
        amount=value,
        effective_from=effective_from,
        is_active=True,
    )
    db.add(rate)
    from app.modules.masters import service

    service.flush_unique(db, message, "duplicate_rate", "effective_from")
    return _rate_out(rate, today)


def withdraw_rate(
    db: Session, actor: Actor, treatment_id: int, rate_id: int, *, version: int | None
) -> dict[str, Any]:
    treatment = _treatment(db, actor, treatment_id, write=True)
    rate = db.scalar(
        scoped(select(ProcedureRate), ProcedureRate, actor).where(
            ProcedureRate.id == rate_id, ProcedureRate.procedure_master_id == treatment.id
        )
    )
    if rate is None:
        raise NotFound("Record not found.")
    check_version(rate, version)
    today = local_today(db, actor.organisation_id)
    if rate.is_active:
        if rate.effective_from <= today:  # rate_on already uses it today
            raise Conflict(
                "This rate is already in force: add a new rate from a later date instead.",
                code="rate_in_use",
            )
        rate.is_active = False
        db.flush()
    return _rate_out(rate, today)


# --- Required details -----------------------------------------------------------------------------


def _requirement_out(row: ProcedureRequirement) -> dict[str, Any]:
    return {
        "id": row.id,
        "label": row.label,
        "detail_type": row.detail_type,
        "required": row.required,
        "sort_order": row.sort_order,
    }


def _active_requirements(db: Session, treatment_id: int) -> list[ProcedureRequirement]:
    return list(
        db.scalars(
            select(ProcedureRequirement)
            .where(
                ProcedureRequirement.procedure_master_id == treatment_id,
                ProcedureRequirement.is_active.is_(True),
            )
            .order_by(
                ProcedureRequirement.sort_order.asc().nulls_last(),
                func.lower(ProcedureRequirement.label),
                ProcedureRequirement.id,
            )
        )
    )


def _requirements_out(db: Session, treatment: Any) -> dict[str, Any]:
    return {
        "version": treatment.version,
        "items": [_requirement_out(r) for r in _active_requirements(db, treatment.id)],
    }


def get_requirements(db: Session, actor: Actor, treatment_id: int) -> dict[str, Any]:
    return _requirements_out(db, _treatment(db, actor, treatment_id, write=False))


def _clean_item(index: int, item: dict[str, Any]) -> dict[str, Any]:
    field = f"items[{index}]"
    try:
        label = coerce(_LABEL, item.get("label"))
        order = coerce(_ORDER, item.get("sort_order"))
    except _Invalid as exc:
        raise _invalid(exc.message, exc.code, field) from None
    if label is None:
        raise _invalid("Label is required.", "required", field)
    if item.get("detail_type") not in DETAIL_TYPES:
        raise _invalid("Choose one of: " + ", ".join(DETAIL_TYPES) + ".", "invalid_value", field)
    return {
        "label": label,
        "detail_type": item["detail_type"],
        "required": bool(item.get("required", False)),
        "sort_order": order,
    }


def replace_requirements(
    db: Session, actor: Actor, treatment_id: int, items: list[dict[str, Any]], *, version: int | None
) -> dict[str, Any]:
    treatment = _treatment(db, actor, treatment_id, write=True)
    check_version(treatment, version)
    existing = {
        r.id: r
        for r in db.scalars(
            select(ProcedureRequirement).where(ProcedureRequirement.procedure_master_id == treatment.id)
        )
    }
    cleaned: list[tuple[int | None, dict[str, Any]]] = []
    labels: set[str] = set()
    for index, item in enumerate(items):
        values = _clean_item(index, item)
        item_id = item.get("id")
        if item_id is not None and item_id not in existing:
            raise NotFound(
                "This required detail was not found.", code="unknown_reference", field=f"items[{index}]"
            )
        if values["label"].lower() in labels:
            raise Conflict(
                "Each required detail needs its own label.", code="duplicate_value", field=f"items[{index}]"
            )
        labels.add(values["label"].lower())
        cleaned.append((item_id, values))
    kept = {item_id for item_id, _ in cleaned if item_id is not None}
    # Deactivate the rows left out first, so a new row may take a label one of them had.
    for row in existing.values():
        if row.id not in kept and row.is_active:
            row.is_active = False
    db.flush()
    for item_id, values in cleaned:
        if item_id is not None:
            row = existing[item_id]
            row.is_active = True
            for name, value in values.items():
                if getattr(row, name) != value:
                    setattr(row, name, value)
        else:
            db.add(
                ProcedureRequirement(
                    organisation_id=actor.organisation_id,
                    procedure_master_id=treatment.id,
                    is_active=True,
                    **values,
                )
            )
    _moved(treatment)
    from app.modules.masters import service

    service.flush_unique(db, "Each required detail needs its own label.", "duplicate_value", "items")
    return _requirements_out(db, treatment)
