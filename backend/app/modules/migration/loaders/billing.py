"""Tax, GST rates, referral agents, corporate discounts and enquiry sources (A.1 9.13.7 and 9.13.8;
F-05-T04; PRD #36 req. 5; tech spec #36 §Architecture, masters table).

- ``Tbl_Tax``: tax rates with their CGST and SGST split; a cess type (its name holds the word
  "cess") is loaded inactive and marked as cess: it is kept for the old bills that carry cess.
- ``Tbl_GSTper``: GST rates. A percentage outside the setting ``masters.valid_gst_rates`` breaks a
  rule of the new system: loaded inactive and listed (``invalid_gst_rate``, REQ-MD-003). The same
  check applies to a tax rate's CGST + SGST. A second source row of a percentage already loaded is
  mapped to the same GST rate (the percentage is unique) and listed.
- ``tbl_Agent``: referral agents; ``amtper`` says whether ``compercent`` is a percentage or an
  amount.
- ``tbl_CorporateDiscount`` and ``tbl_Enqsource``.

Every row is checked by F-04's ``validate_row`` (``common.validated``); inactive source values come
in inactive; a repeat run updates by legacy key.
"""

from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select

from app.modules.masters.catalogue import MASTERS
from app.modules.masters.framework import _Invalid, coerce
from app.modules.masters.models.billing import CorporateDiscount, GstRate, ReferralAgent, TaxRate
from app.modules.masters.models.lists import EnquirySource
from app.modules.migration import convert
from app.modules.migration.engine import RunContext, Section, adopt, upsert_by_legacy
from app.modules.migration.loaders.common import (
    active_values,
    converted,
    created_at,
    current_of,
    read_rows,
    source_active,
    time_zone,
    validated,
)
from app.modules.migration.value_maps import normalise
from app.modules.settings.service import get_setting

TAX = "Tbl_Tax"
GST = "Tbl_GSTper"
AGENT = "tbl_Agent"
CORPORATE = "tbl_CorporateDiscount"
ENQUIRY = "tbl_Enqsource"
VALID_GST_RATES = "masters.valid_gst_rates"
CESS_WORD = "cess"
# How tbl_Agent.amtper names the kind of commission (normalised).
PERCENT_WORDS = frozenset({"percent", "percentage", "per", "%", "p", "pct"})
AMOUNT_WORDS = frozenset({"amount", "amt", "rs", "fixed", "a", "flat"})
_ZERO = Decimal(0)


def valid_gst_rates(ctx: RunContext) -> set[Decimal]:
    """The GST percentages a GST rate may have (setting; an entry that is not a number is ignored)."""
    found: set[Decimal] = set()
    for entry in get_setting(VALID_GST_RATES, organisation_id=ctx.organisation_id, db=ctx.db) or []:
        try:
            found.add(Decimal(str(entry).strip()))
        except InvalidOperation:
            continue
    return found


def percent_label(percent: Decimal) -> str:
    """12.000 -> "12%", 7.50 -> "7.5%"."""
    text = format(percent.normalize(), "f")
    return f"{text}%"


def load_tax(ctx: RunContext) -> None:
    zone, valid = time_zone(ctx), valid_gst_rates(ctx)
    for key, row in read_rows(ctx, TAX):
        name = convert.text(row.get("taxtype"))
        cess = name is not None and CESS_WORD in normalise(name).split()
        data = {
            "name": name,
            "cgst_pct": converted(ctx, TAX, key, "cgst_pct", convert.decimal, row.get("cgstper")),
            "sgst_pct": converted(ctx, TAX, key, "sgst_pct", convert.decimal, row.get("sgstper")),
            "is_cess": cess,
        }
        current = current_of(ctx, TaxRate, TAX, key)
        values, ok = validated(
            ctx, "tax-rates", data, current=current, table=TAX, key=key,
            fallbacks={"cgst_pct": _ZERO, "sgst_pct": _ZERO},
        )  # fmt: skip
        total = (values.get("cgst_pct") or _ZERO) + (values.get("sgst_pct") or _ZERO)
        if not cess and total not in valid:
            ctx.issue(TAX, key, "invalid_gst_rate", field="cgst_pct", target_table="tax_rate")
            ok = False
        active = source_active(ctx, TAX, key, row.get("status")) and not cess
        upsert_by_legacy(
            ctx,
            TaxRate,
            TAX,
            key,
            {
                **values,
                **created_at(ctx, TAX, key, row.get("addedon"), zone),
                **active_values(current, ok and active),
            },
        )


def load_gst(ctx: RunContext) -> None:
    valid = valid_gst_rates(ctx)
    for key, row in read_rows(ctx, GST):
        percent = converted(ctx, GST, key, "percent", convert.decimal, row.get("gstpercent"))
        if percent is None:
            # A GST rate without a percentage is not a rate: listed, and kept in legacy_record.
            ctx.issue(GST, key, "required", field="percent", target_table="gst_rate")
            continue
        current = current_of(ctx, GstRate, GST, key)
        if current is None:
            same = ctx.db.scalar(
                select(GstRate).where(
                    GstRate.organisation_id == ctx.organisation_id, GstRate.percent == percent
                )
            )
            if same is not None:
                adopt(ctx, same, GST, key)
                ctx.issue(
                    GST, key, "duplicate_value", field="percent", target_table="gst_rate", target_id=same.id
                )
                continue
        data = {"name": percent_label(percent), "percent": percent}
        values, ok = validated(ctx, "gst-rates", data, current=current, table=GST, key=key)
        if values.get("percent") is None or values["percent"] not in valid:
            ctx.issue(GST, key, "invalid_gst_rate", field="percent", target_table="gst_rate")
            ok = False
        active = source_active(ctx, GST, key, row.get("status"))
        upsert_by_legacy(ctx, GstRate, GST, key, {**values, **active_values(current, ok and active)})


def _commission(ctx: RunContext, key: str, row: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    value = converted(ctx, AGENT, key, "commission_pct", convert.decimal, row.get("compercent"))
    word = normalise(row.get("amtper"))
    none: dict[str, Any] = {"commission_type": None, "commission_pct": None, "commission_amount": None}
    if word in PERCENT_WORDS:
        kind = "percent"
    elif word in AMOUNT_WORDS:
        kind = "amount"
    elif word == "":
        if value:
            ctx.issue(AGENT, key, "required", field="commission_type", target_table="referral_agent")
            return none, False
        return none, True
    else:
        ctx.issue(AGENT, key, "invalid_value", field="commission_type", target_table="referral_agent")
        return none, False
    if value is None:
        return none, True
    field = "commission_pct" if kind == "percent" else "commission_amount"
    try:  # checked here, so the master's commission rule never sees a value it refuses
        coerce(MASTERS["referral-agents"].field_map[field], value)
    except _Invalid as exc:
        ctx.issue(AGENT, key, exc.code, field=field, target_table="referral_agent")
        return none, False
    return {**none, "commission_type": kind, field: value}, True


def load_agents(ctx: RunContext) -> None:
    for key, row in read_rows(ctx, AGENT):
        commission, commission_ok = _commission(ctx, key, row)
        data = {
            "name": convert.text(row.get("name")),
            "agent_type": convert.text(row.get("agenttype")),
            "address": convert.text(row.get("address")),
            "phone": convert.text(row.get("contactno")),
            "contact_person": convert.text(row.get("contactperson")),
            "email": convert.text(row.get("email")),
            "website": convert.text(row.get("website")),
            **commission,
        }
        current = current_of(ctx, ReferralAgent, AGENT, key)
        values, ok = validated(ctx, "referral-agents", data, current=current, table=AGENT, key=key)
        active = source_active(ctx, AGENT, key, row.get("status"))
        upsert_by_legacy(
            ctx,
            ReferralAgent,
            AGENT,
            key,
            {**values, **active_values(current, ok and commission_ok and active)},
        )


def load_corporate(ctx: RunContext) -> None:
    zone = time_zone(ctx)
    for key, row in read_rows(ctx, CORPORATE):
        data = {
            "name": convert.text(row.get("corporatename")),
            "percent": converted(ctx, CORPORATE, key, "percent", convert.decimal, row.get("discountpercent")),
        }
        current = current_of(ctx, CorporateDiscount, CORPORATE, key)
        values, ok = validated(
            ctx, "corporate-discounts", data, current=current, table=CORPORATE, key=key,
            fallbacks={"percent": _ZERO},
        )  # fmt: skip
        active = source_active(ctx, CORPORATE, key, row.get("status"))
        upsert_by_legacy(
            ctx,
            CorporateDiscount,
            CORPORATE,
            key,
            {
                **values,
                **created_at(ctx, CORPORATE, key, row.get("doneon"), zone),
                **active_values(current, ok and active),
            },
        )


def load_enquiry_sources(ctx: RunContext) -> None:
    for key, row in read_rows(ctx, ENQUIRY):
        current = current_of(ctx, EnquirySource, ENQUIRY, key)
        data = {"name": convert.text(row.get("enqsourcename"))}
        values, ok = validated(ctx, "enquiry-sources", data, current=current, table=ENQUIRY, key=key)
        upsert_by_legacy(ctx, EnquirySource, ENQUIRY, key, {**values, **active_values(current, ok)})


def load_tax_and_gst(ctx: RunContext) -> None:
    load_tax(ctx)
    load_gst(ctx)


def load_referral(ctx: RunContext) -> None:
    load_agents(ctx)
    load_corporate(ctx)
    load_enquiry_sources(ctx)


SECTIONS = (
    Section("tax and GST", load_tax_and_gst),
    Section("referral, corporate and enquiry", load_referral),
)
