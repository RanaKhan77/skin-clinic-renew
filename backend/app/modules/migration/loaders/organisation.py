"""Organisation, branches, departments and the organisation settings (A.1 9.13.1 and 9.13.4;
F-05-T04; PRD #36 req. 5; tech spec #36 §Architecture, masters table).

- ``tbl_Hospital``: its first row (lowest key) is the run's organisation (name, bill header lines,
  legacy key); each row is a branch, matched by its code in the organisation, else created (name
  and address). The legacy key of a ``tbl_Hospital`` row is the branch number other tables carry
  in ``branchid``.
- ``Tbl_Department``: departments of the main branch, all active (D-38), code ``D<legacy id>`` when
  created; ``paymentheadstatus`` becomes ``is_payment_head`` (REQ-DM-004).
- Settings of ``tbl_Hospital`` through F-03's ``load_setting_value`` (the last section of the run).
"""

from typing import Any

from sqlalchemy import func, select

from app.core.errors import AppError
from app.models.base import CODE_LEN
from app.modules.masters.billing import ensure_bill_series_for_branch
from app.modules.migration import convert
from app.modules.migration.engine import RunContext, RunStopped, Section, adopt, resolve, upsert_by_legacy
from app.modules.migration.loaders.common import (
    HOSPITAL,
    MISSING,
    converted,
    first_key,
    main_branch,
    read_rows,
)
from app.modules.org.models import Branch, Department, Organisation
from app.modules.settings.service import Target, load_setting_value

# tbl_Hospital column -> F-03 setting and its conversion.
HOSPITAL_SETTINGS: tuple[tuple[str, str, Any], ...] = (
    ("projecttype", "org.clinic_type", convert.text),
    ("pharmacyseperatebillseries", "billing.pharmacy_separate_series", convert.flag),
    ("pharmacygststatus", "pharmacy.gst_enabled", convert.flag),
    ("paymentheadmandatory", "billing.payment_head_required", convert.flag),
)


def _name(ctx: RunContext, table: str, key: str, value: Any, target: str) -> str:
    name = convert.text(value)
    if name is None:
        ctx.issue(table, key, "required", field="name", target_table=target)
        return MISSING.format(field="name")
    return name


def load_organisation(ctx: RunContext) -> None:
    rows = dict(read_rows(ctx, HOSPITAL))
    if not rows:
        return
    first = first_key(ctx, HOSPITAL)
    assert first is not None
    organisation = ctx.db.get(Organisation, ctx.organisation_id)
    assert organisation is not None
    mapped = resolve(ctx, HOSPITAL, first, "organisation")
    if mapped is None:
        adopt(ctx, organisation, HOSPITAL, first)
    elif mapped != organisation.id:
        raise RunStopped(f"{HOSPITAL} row {first} is mapped to another organisation.")
    row = rows[first]
    headers = [convert.text(row.get(c)) for c in ("billheader", "billheader1")]
    upsert_by_legacy(
        ctx,
        Organisation,
        HOSPITAL,
        first,
        {
            "name": _name(ctx, HOSPITAL, first, row.get("projectname"), "organisation"),
            "bill_header_lines": "\n".join(h for h in headers if h) or None,
        },
    )
    for key, row in rows.items():
        _load_branch(ctx, key, row)


def _load_branch(ctx: RunContext, key: str, row: dict[str, Any]) -> None:
    values: dict[str, Any] = {
        "name": _name(ctx, HOSPITAL, key, row.get("projectname"), "branch"),
        "address": convert.text(row.get("address")),
    }
    if resolve(ctx, HOSPITAL, key, "branch") is None:
        code = convert.text(row.get("branchcode"))
        if code is None or len(code) > CODE_LEN:
            ctx.issue(HOSPITAL, key, "required" if code is None else "too_long", field="code")
            code = f"B{key}"[:CODE_LEN]
        existing = ctx.db.scalar(
            select(Branch).where(
                Branch.organisation_id == ctx.organisation_id, func.lower(Branch.code) == code.lower()
            )
        )
        if existing is not None:
            adopt(ctx, existing, HOSPITAL, key)
        else:
            values["code"] = code
    branch, _ = upsert_by_legacy(ctx, Branch, HOSPITAL, key, values)
    if branch.is_active:
        # As a branch added in Admin (F-02): the bill series of every active bill category, the locked
        # consultation and procedure categories (F-11) included; it creates only what is missing.
        ensure_bill_series_for_branch(ctx.db, ctx.organisation_id, branch.id)


def load_departments(ctx: RunContext) -> None:
    table = "Tbl_Department"
    rows = list(read_rows(ctx, table))
    if not rows:
        return
    branch = main_branch(ctx)
    if branch is None:
        for key, _ in rows:
            ctx.issue(table, key, "no_branch", target_table="department")
        return
    for key, row in rows:
        name = convert.text(row.get("department"))
        values: dict[str, Any] = {
            "name": name or MISSING.format(field="name"),
            "is_payment_head": bool(
                converted(ctx, table, key, "is_payment_head", convert.flag, row.get("paymentheadstatus"))
            ),
        }
        if name is None:
            ctx.issue(table, key, "required", field="name", target_table="department")
        current_id = resolve(ctx, table, key, "department")
        if current_id is None:
            code = f"D{key}"[:CODE_LEN]
            existing = ctx.db.scalar(
                select(Department).where(Department.branch_id == branch.id, Department.code == code)
            )
            if existing is not None:
                adopt(ctx, existing, table, key)
            else:
                values.update(code=code, branch_id=branch.id, is_active=name is not None)
        elif name is None:
            values["is_active"] = False
        upsert_by_legacy(ctx, Department, table, key, values)


def load_settings(ctx: RunContext) -> None:
    first = first_key(ctx, HOSPITAL)
    if first is None:
        return
    row = dict(read_rows(ctx, HOSPITAL))[first]
    for column, key, fn in HOSPITAL_SETTINGS:
        value = converted(ctx, HOSPITAL, first, key, fn, row.get(column))
        if value is None:
            continue
        try:
            outcome = load_setting_value(
                ctx.db, organisation_id=ctx.organisation_id, key=key, value=value, target=Target()
            )
        except AppError as exc:
            ctx.issue(HOSPITAL, first, exc.code, field=key, target_table="setting_value")
            continue
        ctx.count(HOSPITAL, f"settings_{outcome}")
        if outcome != "unchanged":
            ctx.masters_changed = True


SECTIONS = (
    Section("organisation and branches", load_organisation),
    Section("departments", load_departments),
)
SETTINGS = Section("settings", load_settings)
