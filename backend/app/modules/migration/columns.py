"""The column disposition registry (F-05-T02; PRD #36 req. 3; REQ-MIG-102).

Every column of every table a run reads has exactly one disposition:
- ``mapped(target)``: loaded into ``target``;
- ``derived(comparison)``: not loaded, compared with a loaded value (a difference is listed);
- ``archived(reason)``: kept only in ``legacy_record`` (every row read is archived whole);
- ``secret(note)``: never selected by a trial or dry run and never archived, reported or logged.

The tables a run reads are the A.1 tables (9.13.x) with rows (tech spec #36 Open architecture
decision 1); F-22 adds the history tables' columns. A source column without a disposition stops the
run naming table and column (``check_columns``); a registry column the source lacks is accepted
(the staged copy has no ``tbl_Login.password``, A.3). Names compare without regard to case.

The column names are drafted from Master PRD Appendix A.1 (no copy of the source was opened) and are
corrected at the first real trial, whose column check names any difference (tech spec #36
``EXT-36-3``). ``KEYS`` names the column(s) that identify a row: its legacy key.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from app.modules.migration.source import SourceReader

DISPOSITION_KINDS = ("mapped", "derived", "archived", "secret")


@dataclass(frozen=True)
class Disposition:
    kind: str
    note: str

    def __post_init__(self) -> None:
        if self.kind not in DISPOSITION_KINDS:
            raise ValueError(f"Unknown disposition {self.kind!r}")


def mapped(target: str) -> Disposition:
    return Disposition("mapped", target)


def derived(comparison: str) -> Disposition:
    return Disposition("derived", comparison)


def archived(reason: str = "legacy_record only") -> Disposition:
    return Disposition("archived", reason)


def secret(note: str) -> Disposition:
    return Disposition("secret", note)


_CUTOVER = "file copied at cutover (F-22)"
# Who added a master row: kept in legacy_record only. The users are loaded after the masters
# (REQ-MIG-109), so a master's created_by is the run's operator (review #39 F5).
_BY = archived("added by: the user map is built after the masters")
_AT = "created_at (local time to UTC; 1 January 1900 empty)"

COLUMNS: dict[str, dict[str, Disposition]] = {
    # 9.13.1
    "tbl_Hospital": {
        "projectid": mapped("organisation.legacy_id"),
        "projectname": mapped("organisation.name, branch.name"),
        "photopath": archived(_CUTOVER),
        "projecttype": mapped("setting org.clinic_type"),
        "branchcode": mapped("branch.code"),
        "address": mapped("branch.address"),
        "billheader": mapped("organisation.bill_header_lines"),
        "billheader1": mapped("organisation.bill_header_lines"),
        "billyearprefix": derived("compared with the financial-year label of the bill series"),
        "pharmacyseperatebillseries": mapped("setting billing.pharmacy_separate_series"),
        "pharmacygststatus": mapped("setting pharmacy.gst_enabled"),
        "paymentheadmandatory": mapped("setting billing.payment_head_required"),
        "idate": archived("licence date of the old vendor"),
        "storageingb": archived("storage quota of the old vendor"),
    },
    # 9.13.2
    "Tbl_Codes": {
        "Ruby_CodeName": mapped("number_series.key"),
        "Ruby_CodeValue": mapped("number_series_counter.last_number"),
        "branchid": mapped("number_series.branch_id"),
    },
    # 9.13.3
    "tbl_Usertype": {
        "utypeid": mapped("role.legacy_id"),
        "utype": mapped("role.name"),
    },
    "tbl_Login": {
        "uid": mapped("app_user.legacy_id"),
        "username": mapped("app_user.username"),
        "name": mapped("app_user.full_name"),
        "usertype": mapped("user_role"),
        "status": mapped("app_user.is_active"),
        "photopath": archived(_CUTOVER),
        "lastlog": mapped("app_user.last_sign_in_at"),
        "docid": mapped("app_user.doctor_id"),
        "docname": derived("compared with the linked doctor's name"),
        "branchid": mapped("user_branch"),
        "employeestatus": mapped("app_user.is_employee"),
        "empid": mapped("app_user.employee_code"),
        "password": secret("hashed one-way by the final run only (REQ-MD-006, D-34)"),
    },
    # 9.13.4
    "Tbl_Department": {
        "id": mapped("department.legacy_id"),
        "department": mapped("department.name"),
        "paymentheadstatus": mapped("department.is_payment_head"),
    },
    # 9.13.5
    "Tbl_Doctor": {
        "id": mapped("doctor.legacy_id"),
        "docname": mapped("doctor.display_name"),
        "designation": mapped("doctor.designation"),
        "department": mapped("doctor.department_id"),
        "consultationcharge": mapped("doctor.consultation_fee"),
        "freeconsdays": mapped("doctor.free_consultation_days"),
        "regfees": mapped("doctor.registration_fee"),
        "regduration": mapped("doctor.registration_validity_days"),
        "conscomsn": mapped("doctor.consultation_commission_pct"),
        "procecomsn": mapped("doctor.procedure_commission_pct"),
        "photopath": archived(_CUTOVER),
        "addedby": _BY,
        "addedon": mapped(_AT),
        "branchid": mapped("doctor_branch"),
    },
    "Tbl_AppointmentSettings": {
        "id": mapped("doctor_schedule.legacy_id"),
        "docid": mapped("doctor_schedule.doctor_id"),
        "day": mapped("doctor_schedule.weekday"),
        "starttime": mapped("doctor_schedule.start_time (time part)"),
        "endtime": mapped("doctor_schedule.end_time (time part)"),
        "duration": mapped("doctor_schedule.slot_minutes"),
        "branchid": mapped("doctor_schedule.branch_id"),
    },
    # 9.13.6
    "tbl_Treatment": {
        "tid": mapped("procedure_master.legacy_id, code"),
        "tname": mapped("procedure_master.name"),
        "tdescription": mapped("procedure_master.description"),
        "tcost": mapped("procedure_rate.amount"),
        "type": mapped("procedure_master.clinical_type, tax_rate_id"),
        "hsncode": mapped("procedure_master.hsn_sac"),
        "duration": mapped("procedure_master.duration_minutes"),
    },
    # 9.13.7
    "Tbl_Tax": {
        "id": mapped("tax_rate.legacy_id"),
        "taxtype": mapped("tax_rate.name"),
        "cgstper": mapped("tax_rate.cgst_pct"),
        "sgstper": mapped("tax_rate.sgst_pct"),
        "status": mapped("tax_rate.is_active"),
        "addedby": _BY,
        "addedon": mapped(_AT),
    },
    "Tbl_GSTper": {
        "id": mapped("gst_rate.legacy_id"),
        "gstpercent": mapped("gst_rate.percent"),
        "status": mapped("gst_rate.is_active"),
    },
    # 9.13.8
    "tbl_Agent": {
        "id": mapped("referral_agent.legacy_id"),
        "name": mapped("referral_agent.name"),
        "agenttype": mapped("referral_agent.agent_type"),
        "address": mapped("referral_agent.address"),
        "contactno": mapped("referral_agent.phone"),
        "contactperson": mapped("referral_agent.contact_person"),
        "email": mapped("referral_agent.email"),
        "website": mapped("referral_agent.website"),
        "compercent": mapped("referral_agent.commission_pct or commission_amount"),
        "amtper": mapped("referral_agent.commission_type (percent or amount)"),
        "status": mapped("referral_agent.is_active"),
    },
    "tbl_CorporateDiscount": {
        "corporateid": mapped("corporate_discount.legacy_id"),
        "corporatename": mapped("corporate_discount.name"),
        "discountpercent": mapped("corporate_discount.percent"),
        "doneby": _BY,
        "doneon": mapped(_AT),
        "status": mapped("corporate_discount.is_active"),
    },
    "tbl_Enqsource": {
        "enqsourceid": mapped("enquiry_source.legacy_id"),
        "enqsourcename": mapped("enquiry_source.name"),
    },
    # 9.13.9
    "Tbl_VitalMaster": {
        "id": mapped("clinical_field.legacy_id"),
        "vital": mapped("clinical_field.label"),
        "uom": mapped("clinical_field.unit"),
        "status": mapped("clinical_field.is_active"),
        "addedby": _BY,
    },
    "Tbl_Diagnosis": {
        "did": mapped("diagnosis_keyword.legacy_id"),
        "dname": mapped("diagnosis_keyword.name"),
        "status": mapped("diagnosis_keyword.is_active"),
    },
    "Tbl_DocumentType": {
        "id": mapped("document_type.legacy_id"),
        "doctype": mapped("document_type.name"),
        "typefor": mapped("document_type.applies_to"),
    },
    # Version 1 of the reception intake checklist (F-07-T3; tech spec #70 §Contracts, decision 5).
    "Tbl_Questionnaire": {
        "qid": mapped("checklist_question.legacy_id (order of the keys: sort_order)"),
        "question": mapped("checklist_question.text"),
        "type": mapped("checklist_question.kind (Selective -> single choice; descriptive -> free text)"),
    },
    "tbl_LabCategory": {
        "id": mapped("investigation_category.legacy_id"),
        "category": mapped("investigation_category.name"),
    },
    "tbl_Labtest": {
        "testid": mapped("investigation.legacy_id"),
        "testname": mapped("investigation.name"),
        "description": mapped("investigation.description"),
        "labamount": mapped("investigation.cost"),
        "billingamount": mapped("investigation.rate"),
        "normalvalue": mapped("investigation.reference_range"),
        "category": mapped("investigation.investigation_category_id"),
        "doneby": _BY,
        "doneon": mapped(_AT),
        "status": mapped("investigation.is_active"),
    },
    # 9.13.10
    "Tbl_Item": {
        "Ruby_ItemCode": mapped("medicine.legacy_id, item_code"),
        "Ruby_ItemName": mapped("medicine.name"),
        "Ruby_CategoryCode": mapped("medicine.item_category_id"),
        "Ruby_BrandCode": mapped("medicine.item_brand_id"),
        "Ruby_UomCode": mapped("medicine.sale_unit_id"),
        "purchaseuom": mapped("medicine.purchase_unit_id"),
        "noinstrips": mapped("medicine.units_per_pack"),
        "Ruby_ReorderQuantity": mapped("medicine.reorder_level"),
        "Ruby_SalesMargin": mapped("medicine.sales_margin_pct"),
        "Ruby_PurchaseRate": mapped("medicine.last_purchase_rate"),
        "Ruby_Hsncode": mapped("medicine.hsn_code"),
        "Ruby_Gstper": mapped("medicine.gst_rate_id (the GST rate of that percentage)"),
        "Ruby_BarCode": mapped("medicine.barcode"),
        "Ruby_HiddenStatus": mapped("medicine.is_active"),
        "drugname": mapped("medicine.generic_name_id"),
        "pattern": mapped("medicine.default_dosage"),
        "noofdays": mapped("medicine.default_days"),
        "notes": mapped("medicine.notes"),
        "shelfno": mapped("medicine.shelf_id"),
        "Ruby_DoneBy": _BY,
        "Ruby_TimeStamp": mapped(_AT),
    },
    "Tbl_ItemRate": {
        "Ruby_ItemId": mapped("medicine (the item the rate belongs to)"),
        "Ruby_Rate": derived("compared with Tbl_Item.Ruby_PurchaseRate; a difference is listed"),
    },
    "Tbl_TradingCategory": {
        "Ruby_TradingCategoryCode": mapped("item_category.legacy_id"),
        "Ruby_TradingCategoryName": mapped("item_category.name"),
        "Ruby_DoneBy": _BY,
        "Ruby_TimeStamp": mapped(_AT),
    },
    "Tbl_Brand": {
        "Ruby_BrandCode": mapped("item_brand.legacy_id"),
        "Ruby_BrandName": mapped("item_brand.name"),
        "Ruby_DoneBy": _BY,
        "Ruby_TimeStamp": mapped(_AT),
    },
    "Tbl_Uom": {
        "Ruby_UomCode": mapped("unit.legacy_id"),
        "Ruby_UomName": mapped("unit.name"),
        "Ruby_DoneBy": _BY,
        "Ruby_TimeStamp": mapped(_AT),
    },
    "Tbl_Shelf": {
        "id": mapped("shelf.legacy_id"),
        "shelfno": mapped("shelf.name"),
        "addedby": _BY,
        "addedon": mapped(_AT),
        "status": mapped("shelf.is_active"),
    },
    "Tbl_Drug": {
        "id": mapped("generic_name.legacy_id"),
        "dname": mapped("generic_name.name"),
        "status": mapped("generic_name.is_active"),
    },
    "tbl_Category": {
        "catid": mapped("item_category (merged by name; the mapping recorded)"),
        "catname": mapped("item_category.name (merged)"),
    },
    "tbl_Material": {
        "matid": mapped("medicine.legacy_id (consumable, inactive)"),
        "matname": mapped("medicine.name"),
        "matuom": mapped("medicine.sale_unit_id"),
        "matrate": mapped("medicine.last_purchase_rate"),
        "matbrand": mapped("medicine.item_brand_id"),
        "matdate": archived("a 2016 date of the consumables list"),
        "status": mapped("medicine.is_active (loaded inactive)"),
        "avqty": archived("a 2016 quantity, not linked to any stock (A.1)"),
    },
    # 9.13.11
    "Tbl_TradingSupplier": {
        "Ruby_TradingSupplierCode": mapped("supplier.legacy_id, code"),
        "Ruby_SupplierName": mapped("supplier.name"),
        "Ruby_Type": mapped("supplier.supplier_type"),
        "Ruby_LedgerName": mapped("supplier.ledger_name"),
        "Ruby_Address": mapped("supplier.address"),
        "Ruby_PlaceCode": mapped("supplier.place_id"),
        "Ruby_StateCode": mapped("supplier.state_id"),
        "Ruby_CountryCode": mapped("supplier.country_id"),
        "Ruby_Phone": mapped("supplier.phone"),
        "Ruby_EmailId": mapped("supplier.email"),
        "Ruby_ContactPerson": mapped("supplier.contact_person"),
        "Ruby_ContactPersonMobNo": mapped("supplier.contact_mobile"),
        "Ruby_CreditPeriod": mapped("supplier.credit_days"),
        "Ruby_Gstinno": mapped("supplier.gstin"),
        "Ruby_Panno": mapped("supplier.pan"),
        "Ruby_Cstno": mapped("supplier.old_tax_numbers"),
        "Ruby_Tinno": mapped("supplier.old_tax_numbers"),
        "Ruby_CustomerStatus": mapped("supplier.is_also_customer"),
        "Ruby_CustomerCode": mapped("supplier.customer_code"),
        "outstandingamt": archived("compared with the supplier ledger in F-22"),
        "Ruby_DoneBy": _BY,
        "Ruby_TimeStamp": mapped(_AT),
    },
    "Tbl_Place": {
        "Ruby_PlaceCode": mapped("place.legacy_id"),
        "Ruby_PlaceName": mapped("place.name"),
        "Ruby_TimeStamp": mapped(_AT),
    },
    "Tbl_State": {
        "Ruby_StateCode": mapped("state.legacy_id"),
        "Ruby_StateName": mapped("state.name"),
        "Ruby_TimeStamp": mapped(_AT),
    },
    "Tbl_Country": {
        "Ruby_CountryCode": mapped("country.legacy_id"),
        "Ruby_CountryName": mapped("country.name"),
        "Ruby_TimeStamp": mapped(_AT),
    },
    "Tbl_City": {
        "Ruby_CityCode": mapped("city.legacy_id"),
        "Ruby_CityName": mapped("city.name"),
        "Ruby_TimeStamp": mapped(_AT),
    },
    # 9.13.12
    "tbl_ExpenseHead": {
        "id": archived("expense head: home built by F-11 (decision 2)"),
        "head": archived("expense head: home built by F-11 (decision 2)"),
        "type": archived("expense head: home built by F-11 (decision 2)"),
        "branchid": archived("expense head: home built by F-11 (decision 2)"),
        "outstandingamt": archived("opening balance only after the clinic confirms it"),
    },
    "tbl_CommunicationSettings": {
        "id": mapped("setting (legacy key)"),
        "type": mapped("setting messages.* key; templates archived until F-24"),
        "value": mapped("setting value"),
        "status": mapped("setting / template is_active"),
        "branchid": mapped("setting branch"),
    },
    "Tbl_ApiSettings": {
        "id": archived("integration setting: home built by F-24 (decision 3)"),
        "type": archived("integration_setting.provider (F-24)"),
        "apiurl": archived("integration_setting.endpoint (F-24)"),
        "enable": archived("integration_setting.enabled, loaded off (F-24)"),
        "apikey": secret("never read by F-05; stored encrypted by F-24 (REQ-MD-006, decision 3)"),
    },
}

# The single columns read from history tables (F-22's tables), as distinct values with their counts
# and never whole rows: the value maps and the deleted treatments (tech spec #36 Open architecture
# decision 1; review #38 F2, #40 F4). These tables are not archived or column-checked by F-05; a
# value-map or deleted-treatment read of a column not listed here (or listed ``secret``) is refused
# (``readable``). Patients' names, phone numbers and clinical text are never listed.
_VM = "the value map {kind} (distinct values with counts only)"
_DELETED = "procedure_master of a deleted treatment (distinct values with counts only)"
HISTORY_COLUMNS: dict[str, dict[str, Disposition]] = {
    "Tbl_PaymentDetails": {"mode": mapped(_VM.format(kind="payment_mode"))},
    # F-07-T3 (decision 5): the options of the choice questions of version 1 of the reception intake
    # checklist, read as distinct values for the choice questions' keys only; a free-text answer, the
    # patient, visit and user columns are never read. The table itself is F-22's to load.
    "Tbl_QuestionnaireAnswers": {
        "qid": mapped("checklist_question (the choice question the value answers)"),
        "answer": mapped("checklist_option.label (distinct values of choice questions only)"),
    },
    "Tbl_Patient": {
        "gender": mapped(_VM.format(kind="gender")),
        "reference": mapped(_VM.format(kind="referral_source")),
    },
    "Tbl_WalkInPatient": {"gender": mapped(_VM.format(kind="gender"))},
    "Tbl_PatientBills": {"billtype": mapped(_VM.format(kind="bill_category"))},
    "Tbl_AppointmentEntry": {"appointmenttype": mapped(_VM.format(kind="appointment_type"))},
    "Tbl_Purchase": {"purchasetype": mapped(_VM.format(kind="purchase_type"))},
    "Tbl_PurchaseDetails": {"purchasetype": mapped(_VM.format(kind="purchase_type"))},
    "Tbl_OPTreatment": {
        "tid": mapped(f"{_DELETED}: legacy key and code"),
        "tname": mapped(f"{_DELETED}: name"),
        "type": mapped(f"{_DELETED}: clinical type and tax rate"),
        "hsncode": mapped(f"{_DELETED}: HSN/SAC"),
        "rate": mapped(f"{_DELETED}: its rate (the most frequent line)"),
    },
}

# The column(s) that identify a row of each table: its legacy key ("|" between parts).
KEYS: dict[str, tuple[str, ...]] = {
    "tbl_Hospital": ("projectid",),
    "Tbl_Codes": ("Ruby_CodeName", "branchid"),
    "tbl_Usertype": ("utypeid",),
    "tbl_Login": ("uid",),
    "Tbl_Department": ("id",),
    "Tbl_Doctor": ("id",),
    "Tbl_AppointmentSettings": ("id",),
    "tbl_Treatment": ("tid",),
    "Tbl_Tax": ("id",),
    "Tbl_GSTper": ("id",),
    "tbl_Agent": ("id",),
    "tbl_CorporateDiscount": ("corporateid",),
    "tbl_Enqsource": ("enqsourceid",),
    "Tbl_VitalMaster": ("id",),
    "Tbl_Diagnosis": ("did",),
    "Tbl_DocumentType": ("id",),
    "Tbl_Questionnaire": ("qid",),
    "tbl_LabCategory": ("id",),
    "tbl_Labtest": ("testid",),
    "Tbl_Item": ("Ruby_ItemCode",),
    "Tbl_ItemRate": ("Ruby_ItemId",),
    "Tbl_TradingCategory": ("Ruby_TradingCategoryCode",),
    "Tbl_Brand": ("Ruby_BrandCode",),
    "Tbl_Uom": ("Ruby_UomCode",),
    "Tbl_Shelf": ("id",),
    "Tbl_Drug": ("id",),
    "tbl_Category": ("catid",),
    "tbl_Material": ("matid",),
    "Tbl_TradingSupplier": ("Ruby_TradingSupplierCode",),
    "Tbl_Place": ("Ruby_PlaceCode",),
    "Tbl_State": ("Ruby_StateCode",),
    "Tbl_Country": ("Ruby_CountryCode",),
    "Tbl_City": ("Ruby_CityCode",),
    "tbl_ExpenseHead": ("id",),
    "tbl_CommunicationSettings": ("id",),
    "Tbl_ApiSettings": ("id",),
}


def dispositions(table: str) -> dict[str, Disposition]:
    """The registry entry of ``table`` keyed by lower-case column name (empty when unknown)."""
    for name, columns in COLUMNS.items():
        if name.lower() == table.lower():
            return {c.lower(): d for c, d in columns.items()}
    return {}


def disposition(table: str, column: str) -> Disposition | None:
    """The disposition of one column, from the A.1 registry or the history columns; None when it
    has none."""
    found = dispositions(table).get(column.lower())
    if found is not None:
        return found
    for name, columns in HISTORY_COLUMNS.items():
        if name.lower() == table.lower():
            return {c.lower(): d for c, d in columns.items()}.get(column.lower())
    return None


def readable(table: str, column: str) -> bool:
    """A single column may be read as distinct values: it has a disposition that is not secret."""
    found = disposition(table, column)
    return found is not None and found.kind != "secret"


def key_columns(table: str) -> tuple[str, ...]:
    for name, key in KEYS.items():
        if name.lower() == table.lower():
            return key
    return ()


def selectable(table: str, source_columns: Iterable[str], *, include_secrets: bool = False) -> list[str]:
    """The source columns a run may select: every column with a disposition, secrets only when
    ``include_secrets`` (the final run, for the one loader that hashes them)."""
    known = dispositions(table)
    return [
        c
        for c in source_columns
        if c.lower() in known and (include_secrets or known[c.lower()].kind != "secret")
    ]


def check_columns(reader: SourceReader, tables: Sequence[str]) -> str | None:
    """The stop reason naming the first source column without a disposition, else None."""
    missing: list[str] = []
    for table in tables:
        known = dispositions(table)
        missing += [f"{table}.{c}" for c in reader.columns(table) if c.lower() not in known]
    if not missing:
        return None
    more = f" (and {len(missing) - 1} more)" if len(missing) > 1 else ""
    return f"Column {missing[0]} has no disposition in the column registry{more}."
