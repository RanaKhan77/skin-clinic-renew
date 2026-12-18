"""The value maps of the lists the source keeps as free text (F-05-T05; PRD #36 req. 7; REQ-MD-005;
Master PRD A.1 9.13.2, 9.13.6, 9.13.8, 9.13.13; tech spec #36 §Architecture req. 7).

Only the distinct values of one column and their counts are read from a transaction table, never
its rows (``value_maps.build_value_map``). The kinds, each with its F-04 home:

- ``payment_mode``: ``Tbl_PaymentDetails.mode``; ``NIL`` is a bill posting, not a mode; "Cash" is
  proposed to the locked cash value;
- ``gender``: ``Tbl_Patient.gender`` and ``Tbl_WalkInPatient.gender``; empty maps to "Not stated";
- ``bill_category``: ``Tbl_PatientBills.billtype``, plus "Consumables" when the consumables bill
  table has rows; a new category gets a code made from its name and its bill series on every
  active branch (as F-04 does for a category added on the screen);
- ``appointment_type``: the type column of ``Tbl_AppointmentEntry`` (drafted as ``appointmenttype``:
  A.2 does not name it; a source without it is listed, not a stop);
- ``purchase_type``: ``Tbl_Purchase.purchasetype`` and ``Tbl_PurchaseDetails.purchasetype``;
- ``referral_source``: ``Tbl_Patient.reference`` to an enquiry source of the same name, else
  "Other" (the text stays on the map for the clinic); empty is no referral;
- ``bill_series``: the bill counters of ``Tbl_Codes`` (``BillNo...``) to a bill category: proposed
  when the counter's suffix starts exactly one category's name or code (``BillNoPharma`` ->
  Pharmacy); otherwise left for the clinic, and its last number is not loaded until it is mapped;
- ``treatment_category``: each treatment's name to its proposed category (``starting_values``
  keywords, DM-Q-04); a treatment no keyword fits has no proposal.

The clinic reviews and changes the maps on the master review before the final run; a reviewed map
is never re-proposed.
"""

import re
from typing import Any

from sqlalchemy import func, select

from app.modules.masters.models.lists import (
    AppointmentType,
    BillCategory,
    EnquirySource,
    Gender,
    PaymentMode,
    PurchaseType,
)
from app.modules.masters.models.treatments import TreatmentCategory
from app.modules.migration.engine import RunContext, Section
from app.modules.migration.loaders.common import source_name
from app.modules.migration.starting_values import NOT_STATED, OTHER, propose_category
from app.modules.migration.value_maps import ValueMapKind, build_value_map, normalise, read_distinct

CODES = "Tbl_Codes"
BILL_COUNTER_PREFIX = "billno"
CONSUMABLE_BILLS = "Tbl_PatientBillsConsumables"
CONSUMABLES = "Consumables"
BILL_CODE_LEN = 20


def _consumable_bills(ctx: RunContext) -> list[tuple[str, int, str]]:
    rows = {t.lower(): n for t, n in ctx.reader.tables().items()}.get(CONSUMABLE_BILLS.lower(), 0)
    return [(CONSUMABLES, rows, CONSUMABLE_BILLS)] if rows else []


def _bill_code(ctx: RunContext, name: str) -> str:
    """A bill category code from its name (letters and digits, upper case), unique in the
    organisation; the bill series key ``bill.<code>`` follows it."""
    base = re.sub(r"[^A-Za-z0-9]", "", name).upper()[:BILL_CODE_LEN] or "BILL"
    code, n = base, 1
    while (
        ctx.db.scalar(
            select(BillCategory.id).where(
                BillCategory.organisation_id == ctx.organisation_id,
                func.lower(BillCategory.code) == code.lower(),
            )
        )
        is not None
    ):
        n += 1
        code = f"{base[: BILL_CODE_LEN - len(str(n))]}{n}"
    return code


def _new_bill_category(ctx: RunContext, name: str) -> dict[str, Any]:
    """The code of a bill category built from an old bill type; F-04's ``on_activate`` then adds its
    bill series on every active branch."""
    return {"code": _bill_code(ctx, name)}


def _bill_series_candidates(ctx: RunContext) -> dict[str, int]:
    """A bill counter -> the one category whose name or code its suffix starts (``pharma`` ->
    Pharmacy); a counter with no suffix or several matches has no proposal."""
    name = source_name(ctx, CODES)
    if name is None:
        return {}
    categories = [
        (c.id, normalise(c.name).replace(" ", ""), normalise(c.code))
        for c in ctx.db.scalars(
            select(BillCategory).where(
                BillCategory.organisation_id == ctx.organisation_id, BillCategory.is_active.is_(True)
            )
        )
    ]
    found: dict[str, int] = {}
    for value, _ in read_distinct(ctx, name, "Ruby_CodeName"):
        key = normalise(value)
        suffix = key.removeprefix(BILL_COUNTER_PREFIX).replace(" ", "")
        if not key.startswith(BILL_COUNTER_PREFIX) or not suffix:
            continue
        matches = {
            cid for cid, cname, ccode in categories if cname.startswith(suffix) or ccode.startswith(suffix)
        }
        if len(matches) == 1:
            found[key] = matches.pop()
    return found


def _category_candidates(ctx: RunContext) -> dict[str, int]:
    """Each treatment's name -> its proposed category (by keyword)."""
    name = source_name(ctx, "tbl_Treatment")
    if name is None:
        return {}
    categories = {
        normalise(c.name): c.id
        for c in ctx.db.scalars(
            select(TreatmentCategory).where(TreatmentCategory.organisation_id == ctx.organisation_id)
        )
    }
    found: dict[str, int] = {}
    for value, _ in read_distinct(ctx, name, "tname"):
        proposal = propose_category(None if value is None else str(value))
        if proposal is not None and normalise(proposal) in categories:
            found[normalise(value)] = categories[normalise(proposal)]
    return found


PAYMENT_MODE = ValueMapKind(
    code="payment_mode",
    sources=(("Tbl_PaymentDetails", "mode"),),
    target_model=PaymentMode,
    not_a_value=frozenset({"nil"}),
)
GENDER = ValueMapKind(
    code="gender",
    sources=(("Tbl_Patient", "gender"), ("Tbl_WalkInPatient", "gender")),
    target_model=Gender,
    empty_as=NOT_STATED,
)
BILL_CATEGORY = ValueMapKind(
    code="bill_category",
    sources=(("Tbl_PatientBills", "billtype"),),
    target_model=BillCategory,
    extra=_consumable_bills,
    values=_new_bill_category,
)
APPOINTMENT_TYPE = ValueMapKind(
    code="appointment_type",
    sources=(("Tbl_AppointmentEntry", "appointmenttype"),),
    target_model=AppointmentType,
)
PURCHASE_TYPE = ValueMapKind(
    code="purchase_type",
    sources=(("Tbl_Purchase", "purchasetype"), ("Tbl_PurchaseDetails", "purchasetype")),
    target_model=PurchaseType,
)
REFERRAL_SOURCE = ValueMapKind(
    code="referral_source",
    sources=(("Tbl_Patient", "reference"),),
    target_model=EnquirySource,
    not_a_value=frozenset({""}),
    create_missing=False,
    fallback=OTHER,
)
BILL_SERIES = ValueMapKind(
    code="bill_series",
    sources=((CODES, "Ruby_CodeName"),),
    target_model=BillCategory,
    include=lambda key: key.startswith(BILL_COUNTER_PREFIX),
    candidates=_bill_series_candidates,
    create_missing=False,
)
TREATMENT_CATEGORY = ValueMapKind(
    code="treatment_category",
    sources=(("tbl_Treatment", "tname"),),
    target_model=TreatmentCategory,
    candidates=_category_candidates,
    create_missing=False,
)
KINDS = (
    PAYMENT_MODE,
    GENDER,
    BILL_CATEGORY,
    APPOINTMENT_TYPE,
    PURCHASE_TYPE,
    REFERRAL_SOURCE,
    BILL_SERIES,
    TREATMENT_CATEGORY,
)


def load_value_maps(ctx: RunContext) -> None:
    for kind in KINDS:
        build_value_map(ctx, kind)


SECTION = Section("value maps", load_value_maps)
