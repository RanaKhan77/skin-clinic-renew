"""Every master, declared once (F-04-T1; tech spec #25 §Architecture, Open architecture decisions 1
and 3; Master PRD §3.2 "Masters").

Read rule: one of ``view`` or ``manage``; write rule: one of ``manage``. Pharmacy masters
(medicines, suppliers and their lists) are also maintained with ``masters.pharmacy.manage``; the
GST rates and places they use are read with it and written only with ``masters.manage`` (F-04-T2).
Locked values are declared in ``system_values``: F-04 declares ``payment_mode.cash`` and
``appointment_type.consultation``; F-11 adds ``bill_category.consultation`` and ``bill_category.procedure``
(their system code is also their code); later features add the codes they need.

``check_catalogue`` proves the declarations match the models and the permission list (a test runs
it).
"""

from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, or_
from sqlalchemy.orm import Session

from app.core.permissions import PERMISSIONS
from app.core.request_context import Actor
from app.modules.masters import billing, pharmacy, treatments
from app.modules.masters.framework import (
    FIELD_TYPES,
    KINDS,
    LOOKUPS,
    FieldDef,
    FieldError,
    Lookup,
    MasterDef,
)
from app.modules.masters.models.billing import (
    COMMISSION_TYPES,
    CorporateDiscount,
    ExpenseHead,
    GstRate,
    ReferralAgent,
    TaxRate,
)
from app.modules.masters.models.clinical import (
    CLINICAL_FIELD_TYPES,
    AreaOfConcern,
    ClinicalField,
    Concern,
    DiagnosisKeyword,
    DocumentType,
    Investigation,
    InvestigationCategory,
)
from app.modules.masters.models.doctors import Doctor
from app.modules.masters.models.lists import (
    BILL_CODE_PATTERN,
    AppointmentType,
    BillCategory,
    CallOutcome,
    EnquirySource,
    Gender,
    PaymentMode,
    PurchaseType,
)
from app.modules.masters.models.pharmacy import (
    ADJUSTMENT_DIRECTIONS,
    GST_STATE_CODE_PATTERN,
    MEDICINE_KINDS,
    SCHEDULES,
    City,
    Country,
    GenericName,
    ItemBrand,
    ItemCategory,
    Medicine,
    Place,
    Shelf,
    State,
    StockAdjustmentReason,
    Supplier,
    Unit,
)
from app.modules.masters.models.treatments import CLINICAL_TYPES, ProcedureMaster, TreatmentCategory
from app.modules.org.models import Department

VIEW = "masters.view"
MANAGE = "masters.manage"
PHARMACY = "masters.pharmacy.manage"

_ALL = (VIEW,), (MANAGE,)
_PHARMACY_READ = (VIEW, PHARMACY), (MANAGE,)
_PHARMACY_MASTER = (VIEW, PHARMACY), (MANAGE, PHARMACY)

BILLING = "Billing"
FRONT_DESK = "Front desk"
PHARMACY_GROUP = "Pharmacy"
CLINICAL_GROUP = "Clinical"
PLACES_GROUP = "Places"
DOCTORS_GROUP = "Doctors and treatments"

_PERCENT: dict[str, Any] = {"minimum": Decimal(0), "maximum": Decimal(100)}
_NOT_NEGATIVE: dict[str, Any] = {"minimum": Decimal(0)}
_DAYS: dict[str, Any] = {"minimum": 0, "maximum": 3650}
# Minutes in a day: the natural bound of a slot or a treatment's duration.
_MINUTES: dict[str, Any] = {"minimum": 1, "maximum": 24 * 60}
# GSTIN: state code, PAN, entity number, Z, check character; PAN: five letters, four digits, a
# letter (statutory formats; letters in either case).
GSTIN_PATTERN = r"(?i)[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][0-9A-Z]Z[0-9A-Z]"
PAN_PATTERN = r"(?i)[A-Z]{5}[0-9]{4}[A-Z]"


def _name(*, unique: bool = True, **extra: Any) -> FieldDef:
    return FieldDef("name", "Name", "text", required=True, unique=unique, **extra)


def _code(**extra: Any) -> FieldDef:
    return FieldDef("code", "Code", "code", unique=True, **extra)


_ORDER = FieldDef("sort_order", "Order", "int", minimum=0, maximum=9999)


def _simple(
    key: str,
    title: str,
    group: str,
    model: Any,
    rules: tuple[tuple[str, ...], tuple[str, ...]],
    *,
    fields: tuple[FieldDef, ...] = (),
    code: FieldDef | None = None,
    **extra: Any,
) -> MasterDef:
    view, manage = rules
    return MasterDef(
        key=key,
        title=title,
        group=group,
        model=model,
        kind="simple",
        fields=(_name(), code or _code(), *fields, _ORDER),
        match_key=("code", "name"),
        search=("name", "code"),
        view=view,
        manage=manage,
        **extra,
    )


def _tax_rate_dates(row: Mapping[str, Any]) -> FieldError | None:
    start, end = row.get("valid_from"), row.get("valid_to")
    if start is not None and end is not None and end < start:
        return FieldError("valid_to", "invalid_dates", "Valid to must be on or after valid from.")
    return None


def _tax_rate_options(db: Session, actor: Actor) -> list[ColumnElement[bool]]:
    """Offered for new records: valid today, and a cess type only while new bills carry cess
    (setting ``billing.cess_on_new_bills``), so the cess type stays on old records only."""
    from app.modules.settings.service import get_setting

    today = billing.local_today(db, actor.organisation_id)
    clauses: list[ColumnElement[bool]] = [
        or_(TaxRate.valid_from.is_(None), TaxRate.valid_from <= today),
        or_(TaxRate.valid_to.is_(None), TaxRate.valid_to >= today),
    ]
    if not get_setting("billing.cess_on_new_bills", organisation_id=actor.organisation_id, db=db):
        clauses.append(TaxRate.is_cess.is_(False))
    return clauses


def _commission(row: Mapping[str, Any]) -> FieldError | None:
    """A percentage or a fixed amount, matching the commission type; nothing without a type."""
    kind, pct, amount = row.get("commission_type"), row.get("commission_pct"), row.get("commission_amount")
    if kind is None:
        if pct is not None or amount is not None:
            return FieldError(
                "commission_type", "required", "Choose whether the commission is a percent or an amount."
            )
        return None
    needed, other = ("commission_pct", "commission_amount") if kind == "percent" else (
        "commission_amount", "commission_pct"
    )  # fmt: skip
    if row.get(needed) is None:
        return FieldError(needed, "required", "Enter the commission.")
    if row.get(other) is not None:
        return FieldError(other, "invalid_value", f"Leave this empty for a commission by {kind}.")
    return None


_ENTRIES: tuple[MasterDef, ...] = (
    _simple(
        "payment-modes", "Payment modes", BILLING, PaymentMode, _ALL,
        # F-11 (tech spec #95): a payment by this mode asks for a reference.
        fields=(FieldDef("needs_reference", "Needs a reference", "bool", default=False),),
        system_values=(("cash", "Cash"),),
    ),
    _simple(
        "bill-categories", "Bill categories", BILLING, BillCategory, _ALL,
        code=FieldDef(
            "code", "Code", "code", required=True, unique=True, immutable=True, max_length=20,
            pattern=BILL_CODE_PATTERN, pattern_help="Use 1 to 20 letters, digits, - or _.",
        ),
        # F-11 (tech spec #95 Open architecture decision 3): the consultation and procedure bills.
        system_values=(("consultation", "Consultation"), ("procedure", "Procedure")),
        on_activate=billing.ensure_bill_series,
    ),
    # F-11 (tech spec #95 Expense heads): the heads of the day's petty expenses; F-22 loads tbl_ExpenseHead.
    _simple(
        "expense-heads", "Expense heads", BILLING, ExpenseHead, _ALL,
        fields=(FieldDef("type", "Type", "text", max_length=60),),
    ),
    _simple(
        "gst-rates", "GST rates", BILLING, GstRate, _PHARMACY_READ,
        fields=(FieldDef("percent", "Percent", "rate", required=True, unique=True, **_PERCENT),),
    ),
    MasterDef(
        key="tax-rates", title="Tax rates", group=BILLING, model=TaxRate, kind="rich",
        fields=(
            _name(),
            FieldDef("cgst_pct", "CGST %", "rate", required=True, **_PERCENT),
            FieldDef("sgst_pct", "SGST %", "rate", required=True, **_PERCENT),
            FieldDef("igst_pct", "IGST %", "rate", default=Decimal(0), **_PERCENT),
            FieldDef("is_cess", "Cess", "bool", default=False),
            FieldDef("valid_from", "Valid from", "date"),
            FieldDef("valid_to", "Valid to", "date"),
        ),
        match_key=("name",), search=("name",), view=(VIEW,), manage=(MANAGE,),
        check=_tax_rate_dates, options=_tax_rate_options,
    ),
    MasterDef(
        key="referral-agents", title="Referral agents", group=BILLING, model=ReferralAgent, kind="rich",
        fields=(
            _name(),
            FieldDef("agent_type", "Type", "text", max_length=60),
            FieldDef("contact_person", "Contact person", "text"),
            FieldDef("phone", "Phone", "text", max_length=30),
            FieldDef("email", "Email", "text", in_list=False),
            FieldDef("website", "Website", "text", in_list=False),
            FieldDef("address", "Address", "long_text", in_list=False),
            FieldDef("commission_type", "Commission by", "choice", choices=COMMISSION_TYPES),
            FieldDef("commission_pct", "Commission %", "rate", **_PERCENT),
            FieldDef("commission_amount", "Commission amount", "money", minimum=Decimal(0)),
        ),
        match_key=("name",), search=("name", "agent_type", "contact_person", "phone"),
        view=(VIEW,), manage=(MANAGE,), check=_commission,
    ),
    MasterDef(
        key="corporate-discounts", title="Corporate discounts", group=BILLING, model=CorporateDiscount,
        kind="rich",
        fields=(_name(), FieldDef("percent", "Discount %", "rate", required=True, **_PERCENT)),
        match_key=("name",), search=("name",), view=(VIEW,), manage=(MANAGE,),
    ),
    _simple(
        "appointment-types", "Appointment types", FRONT_DESK, AppointmentType, _ALL,
        fields=(
            # F-10 (PRD #62 req. 8): set by the clinic administrator, never matched by name.
            FieldDef("needs_journey", "Needs a journey", "bool", default=False),
            FieldDef("counts_as_session", "Counts as a session", "bool", default=False),
        ),
        system_values=(("consultation", "Consultation"),),
    ),
    _simple("genders", "Genders", FRONT_DESK, Gender, _ALL),
    # F-16 (decision 7910169204 on #106, decision 4): a list the clinic edits; it starts with five values.
    _simple(
        "call-outcomes", "Call outcomes", FRONT_DESK, CallOutcome, _ALL,
        starting_values=("No answer", "Will call back", "Booked", "Not interested", "Wrong number"),
    ),
    _simple("enquiry-sources", "Enquiry sources", FRONT_DESK, EnquirySource, _ALL),
    _simple("purchase-types", "Purchase types", PHARMACY_GROUP, PurchaseType, _PHARMACY_MASTER),
    # F-04-T2: clinical masters (A.1 9.13.9).
    _simple("diagnosis-keywords", "Diagnosis keywords", CLINICAL_GROUP, DiagnosisKeyword, _ALL),
    _simple(
        "document-types", "Document types", CLINICAL_GROUP, DocumentType, _ALL,
        fields=(FieldDef("applies_to", "Applies to", "text", max_length=60),),
    ),
    _simple(
        "investigation-categories", "Investigation categories", CLINICAL_GROUP, InvestigationCategory, _ALL
    ),
    # F-07-T1: the concerns (primary reason, secondary concerns) and areas of an initial assessment
    # (PRD #70 req. 3; VR-012, VR-013). No locked values and no seeded list (decision 7).
    _simple("concerns", "Concerns", CLINICAL_GROUP, Concern, _ALL),
    _simple("areas-of-concern", "Areas of concern", CLINICAL_GROUP, AreaOfConcern, _ALL),
    MasterDef(
        key="investigations", title="Investigations", group=CLINICAL_GROUP, model=Investigation,
        kind="rich",
        fields=(
            _name(),
            FieldDef("investigation_category_id", "Category", "ref", ref="investigation-categories"),
            FieldDef("cost", "Cost", "money", **_NOT_NEGATIVE),
            FieldDef("rate", "Rate", "money", **_NOT_NEGATIVE),
            FieldDef("description", "Description", "long_text", in_list=False),
            FieldDef("reference_range", "Reference range", "long_text", in_list=False),
        ),
        match_key=("name",), search=("name",), view=(VIEW,), manage=(MANAGE,),
    ),
    MasterDef(
        key="clinical-fields", title="Clinical fields", group=CLINICAL_GROUP, model=ClinicalField,
        kind="rich", display="label",
        fields=(
            FieldDef("label", "Label", "text", required=True, unique=True),
            FieldDef("unit", "Unit", "text", max_length=30),
            FieldDef(
                "field_type", "Field type", "choice", required=True, choices=CLINICAL_FIELD_TYPES,
                default="number",
            ),
            FieldDef("normal_range", "Normal range", "text", max_length=60),
            _ORDER,
            FieldDef("required", "Required", "bool", default=False),
        ),
        match_key=("label",), search=("label", "unit"), view=(VIEW,), manage=(MANAGE,),
    ),
    # F-04-T2: pharmacy masters (A.1 9.13.10).
    _simple("item-categories", "Item categories", PHARMACY_GROUP, ItemCategory, _PHARMACY_MASTER),
    _simple("item-brands", "Brands", PHARMACY_GROUP, ItemBrand, _PHARMACY_MASTER),
    _simple("units", "Units", PHARMACY_GROUP, Unit, _PHARMACY_MASTER),
    _simple("shelves", "Shelves", PHARMACY_GROUP, Shelf, _PHARMACY_MASTER),
    _simple("generic-names", "Generic names", PHARMACY_GROUP, GenericName, _PHARMACY_MASTER),
    # F-14-T1 (tech spec #86 decision 3): the clinic's stock adjustment reasons, each with the direction
    # it allows; none seeded (EXT-86-2).
    _simple(
        "stock-adjustment-reasons", "Stock adjustment reasons", PHARMACY_GROUP, StockAdjustmentReason,
        _PHARMACY_MASTER,
        fields=(
            FieldDef(
                "direction", "Direction", "choice", required=True, choices=ADJUSTMENT_DIRECTIONS,
                default="both",
            ),
        ),
    ),
    MasterDef(
        key="medicines", title="Medicines and items", group=PHARMACY_GROUP, model=Medicine, kind="rich",
        fields=(
            FieldDef("item_code", "Item code", "code", required=True, unique=True),
            _name(unique=False),
            FieldDef("kind", "Kind", "choice", required=True, choices=MEDICINE_KINDS, default="medicine"),
            FieldDef("item_category_id", "Category", "ref", ref="item-categories"),
            FieldDef("item_brand_id", "Brand", "ref", ref="item-brands"),
            FieldDef("generic_name_id", "Generic name", "ref", ref="generic-names"),
            FieldDef("generic_name_text", "Generic name (text)", "text", in_list=False),
            FieldDef("sale_unit_id", "Sale unit", "ref", ref="units"),
            FieldDef("purchase_unit_id", "Purchase unit", "ref", ref="units", in_list=False),
            FieldDef(
                "units_per_pack", "Units per pack", "quantity", minimum=Decimal("0.001"), in_list=False
            ),
            FieldDef("reorder_level", "Reorder level", "quantity", in_list=False, **_NOT_NEGATIVE),
            FieldDef("min_stock", "Minimum stock", "quantity", in_list=False, **_NOT_NEGATIVE),
            FieldDef("last_purchase_rate", "Last purchase rate", "money", **_NOT_NEGATIVE),
            FieldDef("sales_margin_pct", "Sales margin %", "rate", in_list=False, **_NOT_NEGATIVE),
            FieldDef("max_discount_pct", "Maximum discount %", "rate", in_list=False, **_PERCENT),
            FieldDef("gst_rate_id", "GST rate", "ref", ref="gst-rates"),
            FieldDef("hsn_code", "HSN code", "text", max_length=20, in_list=False),
            FieldDef("barcode", "Barcode", "text", max_length=60, in_list=False),
            FieldDef("schedule", "Schedule", "choice", required=True, choices=SCHEDULES, default="none"),
            FieldDef("prescription_required", "Prescription required", "bool", default=False),
            FieldDef("default_dosage", "Default dosage", "text", max_length=100, in_list=False),
            FieldDef("default_days", "Default days", "int", in_list=False, **_DAYS),
            FieldDef("shelf_id", "Shelf", "ref", ref="shelves", in_list=False),
            FieldDef("notes", "Notes", "long_text", in_list=False),
        ),
        match_key=("item_code",), fallback_match=("name",),
        search=("item_code", "name", "barcode", "generic_name_text"),
        view=_PHARMACY_MASTER[0], manage=_PHARMACY_MASTER[1],
        prepare=pharmacy.prepare_medicine, check=pharmacy.check_medicine,
    ),
    # F-04-T2: suppliers and places (A.1 9.13.11).
    MasterDef(
        key="suppliers", title="Suppliers", group=PHARMACY_GROUP, model=Supplier, kind="rich",
        fields=(
            _code(),
            _name(unique=False),
            FieldDef("supplier_type", "Type", "text", max_length=60),
            FieldDef("ledger_name", "Ledger name", "text", in_list=False),
            FieldDef("address", "Address", "long_text", in_list=False),
            FieldDef("place_id", "Place", "ref", ref="places"),
            FieldDef("state_id", "State", "ref", ref="states"),
            FieldDef("country_id", "Country", "ref", ref="countries", in_list=False),
            FieldDef("phone", "Phone", "text", max_length=30),
            FieldDef("email", "Email", "text", in_list=False),
            FieldDef("contact_person", "Contact person", "text", in_list=False),
            FieldDef("contact_mobile", "Contact mobile", "text", max_length=30, in_list=False),
            FieldDef("credit_days", "Credit days", "int", **_DAYS),
            FieldDef(
                "gstin", "GSTIN", "text", max_length=15, pattern=GSTIN_PATTERN,
                pattern_help="Enter the 15-character GSTIN.",
            ),
            FieldDef(
                "pan", "PAN", "text", max_length=10, in_list=False, pattern=PAN_PATTERN,
                pattern_help="Enter the 10-character PAN.",
            ),
            FieldDef("old_tax_numbers", "Old tax numbers", "long_text", in_list=False),
            FieldDef("is_also_customer", "Also a customer", "bool", default=False, in_list=False),
            FieldDef("customer_code", "Customer code", "code", in_list=False),
            FieldDef("drug_licence_number", "Drug licence number", "text", max_length=100, in_list=False),
            FieldDef("bank_details", "Bank details", "long_text", in_list=False),
        ),
        match_key=("code", "name"), search=("name", "code", "supplier_type", "phone", "gstin"),
        view=_PHARMACY_MASTER[0], manage=_PHARMACY_MASTER[1],
    ),
    _simple("countries", "Countries", PLACES_GROUP, Country, _PHARMACY_READ),
    _simple(
        "states", "States", PLACES_GROUP, State, _PHARMACY_READ,
        fields=(
            FieldDef(
                "gst_state_code", "GST state code", "text", max_length=2, unique=True,
                pattern=GST_STATE_CODE_PATTERN, pattern_help="Use the two-digit GST state code.",
            ),
            FieldDef("country_id", "Country", "ref", ref="countries"),
        ),
    ),
    _simple("places", "Places", PLACES_GROUP, Place, _PHARMACY_READ),
    _simple("cities", "Cities", PLACES_GROUP, City, _PHARMACY_READ),
    # F-04-T3: doctors (A.1 9.13.5); their branches, weekly timings and user link have their own
    # routes (masters/doctors.py).
    MasterDef(
        key="doctors", title="Doctors", group=DOCTORS_GROUP, model=Doctor, kind="rich",
        fields=(
            _name(),
            FieldDef("designation", "Designation", "text"),
            FieldDef("department_id", "Department", "ref", ref="departments"),
            FieldDef("consultation_fee", "Consultation fee", "money", **_NOT_NEGATIVE),
            FieldDef("free_consultation_days", "Free revisit days", "int", in_list=False, **_DAYS),
            FieldDef("registration_fee", "Registration fee", "money", in_list=False, **_NOT_NEGATIVE),
            FieldDef(
                "registration_validity_days", "Registration valid (days)", "int", in_list=False, **_DAYS
            ),
            FieldDef(
                "consultation_commission_pct", "Consultation commission %", "rate", in_list=False, **_PERCENT
            ),
            FieldDef("procedure_commission_pct", "Procedure commission %", "rate", in_list=False, **_PERCENT),
            FieldDef("registration_number", "Registration number", "text", max_length=60),
            FieldDef("qualification", "Qualification", "text", in_list=False),
            FieldDef(
                "photo_file_id", "Photo", "file", file_category="doctor_photo", in_list=False,
                importable=False,
            ),
            FieldDef(
                "signature_file_id", "Signature", "file", file_category="doctor_signature", in_list=False,
                importable=False,
            ),
            FieldDef("slot_minutes", "Slot (minutes)", "int", **_MINUTES),
        ),
        match_key=("name",), search=("name", "designation", "registration_number"),
        view=(VIEW,), manage=(MANAGE,),
    ),
    # F-04-T3: treatment categories and treatments (A.1 9.13.6); a treatment's dated rates and
    # required details have their own routes (masters/treatments.py).
    _simple(
        "treatment-categories", "Treatment categories", DOCTORS_GROUP, TreatmentCategory, _ALL,
        fields=(
            FieldDef("default_sessions", "Default sessions", "int", minimum=1),
            FieldDef("consent_required", "Consent required", "bool", default=False),
            FieldDef("photos_required", "Photos required", "bool", default=False),
        ),
    ),
    MasterDef(
        key="treatments", title="Procedures and pricing", group=DOCTORS_GROUP, model=ProcedureMaster,
        kind="rich",
        fields=(
            _code(),
            _name(),
            FieldDef("description", "Description", "long_text", in_list=False),
            FieldDef("treatment_category_id", "Category", "ref", ref="treatment-categories"),
            FieldDef("clinical_type", "Type", "choice", required=True, choices=CLINICAL_TYPES),
            FieldDef("is_clinical", "Clinical", "bool", default=True, in_list=False),
            FieldDef("tax_rate_id", "Tax rate", "ref", ref="tax-rates"),
            FieldDef("hsn_sac", "HSN/SAC", "text", max_length=20, in_list=False),
            FieldDef("duration_minutes", "Duration (minutes)", "int", **_MINUTES),
            FieldDef("default_sessions", "Sessions", "int", minimum=1),
            FieldDef("consent_required", "Consent required", "bool", default=False, in_list=False),
            FieldDef("photos_required", "Photos required", "bool", default=False, in_list=False),
            FieldDef("payment_before_queue", "Payment before queue", "bool", in_list=False),
            FieldDef("package_validity_months", "Package validity (months)", "int", minimum=1),
            FieldDef("room", "Room", "text", max_length=60),
            FieldDef("machine", "Machine", "text", max_length=60, in_list=False),
        ),
        match_key=("code", "name"), search=("name", "code", "hsn_sac"),
        view=(VIEW,), manage=(MANAGE,), prepare=treatments.prepare_treatment,
    ),
)  # fmt: skip

MASTERS: dict[str, MasterDef] = {m.key: m for m in _ENTRIES}

# Reference targets maintained by other features: F-02's departments (a doctor's department). A
# department of a branch the actor does not see is answered like a missing one.
LOOKUPS.update({"departments": Lookup(key="departments", title="Departments", model=Department)})

_CORE = {"id", "created_at", "created_by", "updated_at", "updated_by", "is_active", "version"}
_SHARED = _CORE | {"organisation_id", "legacy_source", "legacy_table", "legacy_id"}


def check_catalogue(entries: Iterable[MasterDef]) -> list[str]:
    """Problems in the declarations: each field is a column of its model, each reference names a
    declared master, each permission code exists, each table has the shared columns and legacy
    trace. Empty when the catalogue is sound."""
    entries = list(entries)
    keys = [m.key for m in entries]
    problems = [f"{k}: declared twice" for k in sorted({k for k in keys if keys.count(k) > 1})]
    for m in entries:
        columns = set(m.model.__table__.c.keys())
        where = f"{m.key}"
        if m.kind not in KINDS:
            problems.append(f"{where}: unknown kind {m.kind!r}")
        if missing := sorted(_SHARED - columns):
            problems.append(f"{where}: table {m.model.__tablename__} lacks {missing}")
        names = [f.name for f in m.fields]
        for f in m.fields:
            if f.name not in columns:
                problems.append(f"{where}: field {f.name} is not a column of {m.model.__tablename__}")
            if f.type not in FIELD_TYPES:
                problems.append(f"{where}: field {f.name} has unknown type {f.type!r}")
            if f.type == "ref" and f.ref not in keys and f.ref not in LOOKUPS:
                problems.append(f"{where}: field {f.name} refers to undeclared master {f.ref!r}")
            if f.type != "ref" and f.ref is not None:
                problems.append(f"{where}: field {f.name} names a master but is not a reference")
            if f.file_category is not None and f.type != "file":
                problems.append(f"{where}: field {f.name} has a file category but is not a file")
            if f.type == "choice" and not f.choices:
                problems.append(f"{where}: choice field {f.name} has no choices")
        if len(set(names)) != len(names):
            problems.append(f"{where}: a field is declared twice")
        for attr in ("match_key", "search", "fallback_match"):
            if unknown := [n for n in getattr(m, attr) if n not in names]:
                problems.append(f"{where}: {attr} names unknown fields {unknown}")
        if m.display not in columns:
            problems.append(f"{where}: display column {m.display} is not a column")
        for attr in ("view", "manage"):
            codes = getattr(m, attr)
            if not codes:
                problems.append(f"{where}: no {attr} permission")
            for code in codes:
                if code not in PERMISSIONS:
                    problems.append(f"{where}: unknown permission {code}")
        if m.system_values and "system_code" not in columns:
            problems.append(f"{where}: locked values need a system_code column")
    return problems
