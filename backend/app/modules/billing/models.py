"""Bills, their lines and versions, payments with their mode lines and allocations, refunds, expenses, day
closes and the print record (F-11-T1 schema; Master PRD F-11-T01; PRD #95 req. 1, 10 to 19; tech spec #95
§Contracts, migration ``f_11_billing``; Master PRD §12 4.13; Appendix A.2 9.14.5, 9.14.6, 9.14.8).

Every table belongs to the organisation and a branch (inv#2: ``scoped``), has the shared columns,
``version`` and the legacy trace (inv#14), and is audited by the session hook (inv#6). Money is
``numeric(12,2)``, rates and percentages ``numeric(7,3)``, quantities ``numeric(12,3)`` (inv#10); times are
UTC and the ``*_date`` / ``*_on`` columns are the branch's calendar dates. Nothing is deleted (inv#5): a
bill is cancelled with a reason, an edit keeps the earlier version, a refund reverses money, an expense
is deactivated with a reason and a close is reopened as history. Free text is masked in the audit row
(``__audit_masked__``, inv#21). The expense heads are an organisation-wide master
(``masters/models/billing.ExpenseHead``). F-22 loads the clinic's past bills, lines and payments with
``origin = migration`` and their stored amounts (REQ-PRT-007).
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import (
    NAME_LEN,
    Base,
    BranchScoped,
    CoreColumns,
    LegacyTrace,
    Money,
    Quantity,
    Rate,
)
from app.modules.billing import rules
from app.modules.masters.models.lists import sources, table_args

ADDED = "(added)"
BILLS = "Tbl_PatientBills"  # A.2 9.14.6, loaded by F-22
LINES = "Tbl_OPTreatment"  # A.2 9.14.5
PAYMENTS = "Tbl_PaymentDetails"  # A.2 9.14.8

STATUS_LEN = 20
# A bill, receipt or refund number as its series formats it: a format of up to 60 characters
# (``numbering.PATTERN_LENGTH``) with a branch code of up to 30, the financial year and up to 12 digits
# (``numbering.MAX_PADDING``) stays within 100. The default bill format with the locked code
# ``consultation`` already passes 30 characters (``ORGA1/consultation/2026-27/0001``).
DOCUMENT_NUMBER_LEN = 100
REASON_LEN = rules.REASON_MAX
REFERENCE_LEN = 60
HSN_LEN = 20

# The six F-11 prints recorded in ``document_print`` (REQ-PRT-008).
DOCUMENT_KINDS = (
    "consultation_bill",
    "procedure_bill",
    "consolidated_bill",
    "receipt",
    "refund_note",
    "day_close",
)
PURPOSES = ("print", "download")
CLOSED = "closed"
REOPENED = "reopened"
CLOSE_STATUSES = (CLOSED, REOPENED)
OPENING_SOURCES = ("entered", "carried")

_PCT = "BETWEEN 0 AND 100"


def _fk(table: str) -> ForeignKey:
    return ForeignKey(f"{table}.id", ondelete="RESTRICT")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


def _not_negative(*columns: str) -> str:
    return " AND ".join(f"{c} >= 0" for c in columns)


def _together(flag: str, *columns: str) -> str:
    """Every column is set exactly when ``flag`` holds."""
    return " AND ".join(f"({flag}) = ({c} IS NOT NULL)" for c in columns)


_MONEY = ("gross", "discount", "taxable", "cgst", "sgst", "igst", "cess")
_MIGRATION = f"origin = '{rules.MIGRATION}'"


class Bill(CoreColumns, BranchScoped, LegacyTrace, Base):
    """A bill of one visit of a patient at the visit's branch, with its number from the category's series,
    its stored amounts and its payment status (REQ-BIL-001, REQ-BIL-008, D-33)."""

    __tablename__ = "bill"
    __audit_masked__ = ("cancel_reason",)

    patient_id: Mapped[int] = mapped_column(BigInteger, _fk("patient"), nullable=False)
    visit_id: Mapped[int | None] = mapped_column(
        BigInteger, _fk("visit"), comment="Empty only for a bill loaded by the migration"
    )
    bill_category_id: Mapped[int] = mapped_column(BigInteger, _fk("bill_category"), nullable=False)
    kind: Mapped[str] = mapped_column(
        String(STATUS_LEN), nullable=False, comment="The category's locked code copied at save"
    )
    bill_number: Mapped[str] = mapped_column(String(DOCUMENT_NUMBER_LEN), nullable=False)
    bill_date: Mapped[date] = mapped_column(Date, nullable=False, comment="The branch's date at save")
    billed_at: Mapped[datetime] = mapped_column(nullable=False)
    doctor_id: Mapped[int | None] = mapped_column(BigInteger, _fk("doctor"))
    department_id: Mapped[int | None] = mapped_column(BigInteger, _fk("department"))
    payment_head_id: Mapped[int | None] = mapped_column(
        BigInteger, _fk("department"), comment="A department marked as a payment head"
    )
    gross: Mapped[Decimal] = mapped_column(Money, nullable=False)
    discount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    taxable: Mapped[Decimal] = mapped_column(Money, nullable=False)
    cgst: Mapped[Decimal] = mapped_column(Money, nullable=False)
    sgst: Mapped[Decimal] = mapped_column(Money, nullable=False)
    igst: Mapped[Decimal] = mapped_column(Money, nullable=False)
    cess: Mapped[Decimal] = mapped_column(Money, nullable=False)
    net: Mapped[Decimal] = mapped_column(Money, nullable=False, comment="The sum of the line amounts")
    round_off: Mapped[Decimal] = mapped_column(Money, nullable=False, comment="total - net")
    total: Mapped[Decimal] = mapped_column(Money, nullable=False, comment="To the rupee by billing.rounding")
    allocated_amount: Mapped[Decimal] = mapped_column(Money, nullable=False, server_default="0")
    refunded_amount: Mapped[Decimal] = mapped_column(Money, nullable=False, server_default="0")
    status: Mapped[str] = mapped_column(String(STATUS_LEN), nullable=False, server_default=rules.UNPAID)
    settled_by: Mapped[int | None] = mapped_column(BigInteger, _fk("app_user"))
    settled_at: Mapped[datetime | None] = mapped_column()
    edited_by: Mapped[int | None] = mapped_column(BigInteger, _fk("app_user"))
    edited_at: Mapped[datetime | None] = mapped_column()
    edit_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    cancel_reason: Mapped[str | None] = mapped_column(String(REASON_LEN))
    cancelled_by: Mapped[int | None] = mapped_column(BigInteger, _fk("app_user"))
    cancelled_at: Mapped[datetime | None] = mapped_column()
    origin: Mapped[str] = mapped_column(
        String(STATUS_LEN), nullable=False, server_default=rules.CLINIC, comment="clinic or migration"
    )

    __table_args__ = table_args(
        "bill",
        f"Source: {BILLS} (A.2 9.14.6); legacy_id <- autoid; addedby, addedon -> created_by, created_at",
        CheckConstraint(_in("kind", rules.BILL_KINDS), name="kind"),
        CheckConstraint(_in("status", rules.STATUSES), name="status"),
        CheckConstraint(_in("origin", rules.ORIGINS), name="origin"),
        CheckConstraint(f"{_MIGRATION} OR visit_id IS NOT NULL", name="visit_unless_migration"),
        CheckConstraint(
            _not_negative(*_MONEY, "net", "total", "allocated_amount", "refunded_amount"),
            name="amounts_not_negative",
        ),
        CheckConstraint(f"{_MIGRATION} OR total = net + round_off", name="total_is_net_plus_round_off"),
        CheckConstraint("refunded_amount <= allocated_amount", name="refunded_within_allocated"),
        CheckConstraint("allocated_amount - refunded_amount <= total", name="received_within_total"),
        CheckConstraint(
            f"{_MIGRATION} OR ("
            + _together(f"status = '{rules.CANCELLED}'", "cancel_reason", "cancelled_by", "cancelled_at")
            + ")",
            name="cancelled_together",
        ),
        CheckConstraint("edit_count >= 0", name="edit_count_range"),
        UniqueConstraint("branch_id", "bill_number"),
    )


class BillLine(CoreColumns, BranchScoped, LegacyTrace, Base):
    """A line of a bill with the item's name, HSN/SAC, tax percentages and rate copied at save, so a later
    master or setting change never alters it (inv#20), and the journey it belongs to (D-33)."""

    __tablename__ = "bill_line"
    __audit_masked__ = ("comment",)

    bill_id: Mapped[int] = mapped_column(BigInteger, _fk("bill"), nullable=False)
    line_no: Mapped[int] = mapped_column(Integer, nullable=False, comment="1, 2, 3 ... within the bill")
    item_kind: Mapped[str] = mapped_column(String(STATUS_LEN), nullable=False)
    procedure_master_id: Mapped[int | None] = mapped_column(BigInteger, _fk("procedure_master"))
    doctor_id: Mapped[int | None] = mapped_column(BigInteger, _fk("doctor"), comment="Fee lines: the doctor")
    item_name: Mapped[str] = mapped_column(String(NAME_LEN), nullable=False, comment="Name at save")
    hsn_sac: Mapped[str | None] = mapped_column(String(HSN_LEN), comment="HSN/SAC at save")
    clinical_type: Mapped[str | None] = mapped_column(String(STATUS_LEN), comment="Medical or Cosmetic")
    tax_rate_id: Mapped[int | None] = mapped_column(BigInteger, _fk("tax_rate"))
    cgst_pct: Mapped[Decimal] = mapped_column(Rate, nullable=False, server_default="0")
    sgst_pct: Mapped[Decimal] = mapped_column(Rate, nullable=False, server_default="0")
    igst_pct: Mapped[Decimal] = mapped_column(Rate, nullable=False, server_default="0")
    cess_pct: Mapped[Decimal] = mapped_column(Rate, nullable=False, server_default="0")
    entry_mode: Mapped[str] = mapped_column(String(10), nullable=False, server_default=rules.EXCLUSIVE)
    rate: Mapped[Decimal | None] = mapped_column(Money)
    quantity: Mapped[Decimal] = mapped_column(Quantity, nullable=False, server_default="1")
    gross: Mapped[Decimal] = mapped_column(Money, nullable=False)
    discount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    discount_pct: Mapped[Decimal | None] = mapped_column(Rate, comment="A manual or corporate percent")
    corporate_discount_id: Mapped[int | None] = mapped_column(BigInteger, _fk("corporate_discount"))
    corporate_discount_name: Mapped[str | None] = mapped_column(String(NAME_LEN), comment="Name at save")
    taxable: Mapped[Decimal] = mapped_column(Money, nullable=False)
    cgst: Mapped[Decimal] = mapped_column(Money, nullable=False)
    sgst: Mapped[Decimal] = mapped_column(Money, nullable=False)
    igst: Mapped[Decimal] = mapped_column(Money, nullable=False)
    cess: Mapped[Decimal] = mapped_column(Money, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    comment: Mapped[str | None] = mapped_column(String(REASON_LEN))
    journey_id: Mapped[int | None] = mapped_column(BigInteger, _fk("treatment_journey"))

    __table_args__ = table_args(
        "bill_line",
        f"Source: {LINES} (A.2 9.14.5) and the tax fields of {BILLS} (9.14.6); legacy_id <- id",
        CheckConstraint(_in("item_kind", rules.LINE_KINDS), name="item_kind"),
        CheckConstraint(_in("entry_mode", rules.ENTRY_MODES), name="entry_mode"),
        CheckConstraint("line_no >= 1", name="line_no_range"),
        CheckConstraint("quantity > 0", name="quantity_range"),
        CheckConstraint(
            _not_negative(*_MONEY, "amount") + " AND (rate IS NULL OR rate >= 0)", name="amounts_not_negative"
        ),  # fmt: skip
        CheckConstraint("discount <= gross", name="discount_within_gross"),
        CheckConstraint("amount = taxable + cgst + sgst + igst + cess", name="amount_adds_up"),
        CheckConstraint(
            " AND ".join(f"{c} {_PCT}" for c in ("cgst_pct", "sgst_pct", "igst_pct", "cess_pct"))
            + f" AND (discount_pct IS NULL OR discount_pct {_PCT})",
            name="percent_range",
        ),
    )


class BillVersion(CoreColumns, BranchScoped, LegacyTrace, Base):
    """The bill and its lines before an edit, with the reason (append-only; REQ-BIL-005, REQ-PRT-005)."""

    __tablename__ = "bill_version"
    __audit_masked__ = ("reason", "snapshot")

    bill_id: Mapped[int] = mapped_column(BigInteger, _fk("bill"), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False, comment="1, 2, 3 ... within the bill")
    snapshot: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, comment="The bill and its lines before the edit; amounts as decimal strings"
    )
    reason: Mapped[str] = mapped_column(String(REASON_LEN), nullable=False)

    __table_args__ = table_args(
        "bill_version",
        "Added (F-11); append-only",
        CheckConstraint("number >= 1", name="number_range"),
        UniqueConstraint("bill_id", "number"),
    )


class Payment(CoreColumns, BranchScoped, LegacyTrace, Base):
    """Money received from a patient, with its receipt number; what is not applied to bills stays on
    account (REQ-BIL-002, REQ-BIL-003, D-20). Never edited; corrections are refunds."""

    __tablename__ = "payment"
    __audit_masked__ = ("note",)

    patient_id: Mapped[int] = mapped_column(BigInteger, _fk("patient"), nullable=False)
    receipt_number: Mapped[str] = mapped_column(String(DOCUMENT_NUMBER_LEN), nullable=False)
    paid_at: Mapped[datetime] = mapped_column(nullable=False)
    paid_on: Mapped[date] = mapped_column(Date, nullable=False, comment="The branch's date")
    amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    allocated_amount: Mapped[Decimal] = mapped_column(
        Money, nullable=False, server_default="0", comment="Applied to bills; the rest is on account"
    )
    note: Mapped[str | None] = mapped_column(String(REASON_LEN))
    origin: Mapped[str] = mapped_column(String(STATUS_LEN), nullable=False, server_default=rules.CLINIC)

    __table_args__ = table_args(
        "payment",
        f"Source: {PAYMENTS} BillSettle and PaymentEntry rows (A.2 9.14.8); legacy_id <- id",
        CheckConstraint("amount > 0", name="amount_range"),
        CheckConstraint("allocated_amount >= 0", name="allocated_range"),
        CheckConstraint("allocated_amount <= amount", name="allocated_within_amount"),
        CheckConstraint(_in("origin", rules.ORIGINS), name="origin"),
        UniqueConstraint("branch_id", "receipt_number"),
    )


class PaymentModeLine(CoreColumns, BranchScoped, LegacyTrace, Base):
    """One mode of a payment (cash, card, UPI ...) with its amount and reference; the lines add up to the
    payment (checked by the service)."""

    __tablename__ = "payment_mode_line"
    __audit_masked__ = ("reference",)

    payment_id: Mapped[int] = mapped_column(BigInteger, _fk("payment"), nullable=False, index=True)
    payment_mode_id: Mapped[int] = mapped_column(BigInteger, _fk("payment_mode"), nullable=False, index=True)
    amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    reference: Mapped[str | None] = mapped_column(String(REFERENCE_LEN), comment="Card: last four digits")

    __table_args__ = table_args(
        "payment_mode_line",
        f"Source: {PAYMENTS}.mode, cardno (A.2 9.14.8)",
        CheckConstraint("amount > 0", name="amount_range"),
    )


class PaymentAllocation(CoreColumns, BranchScoped, LegacyTrace, Base):
    """Money of a payment applied to a bill, dated when it is applied."""

    __tablename__ = "payment_allocation"

    payment_id: Mapped[int] = mapped_column(BigInteger, _fk("payment"), nullable=False, index=True)
    bill_id: Mapped[int] = mapped_column(BigInteger, _fk("bill"), nullable=False, index=True)
    amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    allocated_on: Mapped[date] = mapped_column(Date, nullable=False, comment="The branch's date")

    __table_args__ = table_args(
        "payment_allocation",
        f"Source: {PAYMENTS}.billno (A.2 9.14.8)",
        CheckConstraint("amount > 0", name="amount_range"),
    )


class Refund(CoreColumns, BranchScoped, LegacyTrace, Base):
    """Money returned against a bill by a holder of the approve-refunds right, with its number from the
    receipt series and a reason (REQ-BIL-005)."""

    __tablename__ = "refund"
    __audit_masked__ = ("reason", "reference")

    bill_id: Mapped[int] = mapped_column(BigInteger, _fk("bill"), nullable=False, index=True)
    patient_id: Mapped[int] = mapped_column(BigInteger, _fk("patient"), nullable=False)
    refund_number: Mapped[str] = mapped_column(String(DOCUMENT_NUMBER_LEN), nullable=False)
    refunded_at: Mapped[datetime] = mapped_column(nullable=False)
    refunded_on: Mapped[date] = mapped_column(Date, nullable=False, comment="The branch's date")
    amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    payment_mode_id: Mapped[int] = mapped_column(BigInteger, _fk("payment_mode"), nullable=False)
    reference: Mapped[str | None] = mapped_column(String(REFERENCE_LEN))
    reason: Mapped[str] = mapped_column(String(REASON_LEN), nullable=False)
    approved_by: Mapped[int] = mapped_column(BigInteger, _fk("app_user"), nullable=False)

    __table_args__ = table_args(
        "refund",
        "Added (F-11; Master PRD §12 4.13)",
        CheckConstraint("amount > 0", name="amount_range"),
        UniqueConstraint("branch_id", "refund_number"),
    )


class Expense(CoreColumns, BranchScoped, LegacyTrace, Base):
    """A petty expense of the day, paid by a payment mode; removed by deactivation with a reason while the
    day is open."""

    __tablename__ = "expense"
    __audit_masked__ = ("note", "deactivate_reason")

    expense_head_id: Mapped[int] = mapped_column(BigInteger, _fk("expense_head"), nullable=False)
    spent_on: Mapped[date] = mapped_column(Date, nullable=False, comment="The branch's date")
    amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    payment_mode_id: Mapped[int] = mapped_column(BigInteger, _fk("payment_mode"), nullable=False)
    note: Mapped[str | None] = mapped_column(String(REASON_LEN))
    deactivate_reason: Mapped[str | None] = mapped_column(String(REASON_LEN), comment="Set when removed")

    __table_args__ = table_args(
        "expense",
        "Added (F-11; Master PRD §12 4.13)",
        CheckConstraint("amount > 0", name="amount_range"),
        CheckConstraint("is_active OR deactivate_reason IS NOT NULL", name="removed_with_reason"),
    )


class DayClose(CoreColumns, BranchScoped, LegacyTrace, Base):
    """The close of a branch's day with every figure stored for the print; a reopen keeps the row as
    history and the next close adds a new one (REQ-BIL-006; PO decision 6)."""

    __tablename__ = "day_close"
    __audit_masked__ = ("difference_reason", "reopen_reason")

    business_date: Mapped[date] = mapped_column(Date, nullable=False, comment="The branch's date closed")
    status: Mapped[str] = mapped_column(String(STATUS_LEN), nullable=False, server_default=CLOSED)
    opening_cash: Mapped[Decimal] = mapped_column(Money, nullable=False)
    opening_source: Mapped[str] = mapped_column(String(10), nullable=False, comment="entered or carried")
    collected: Mapped[Decimal] = mapped_column(Money, nullable=False)
    refunded: Mapped[Decimal] = mapped_column(Money, nullable=False)
    expenses: Mapped[Decimal] = mapped_column(Money, nullable=False)
    expected_cash: Mapped[Decimal] = mapped_column(Money, nullable=False)
    counted_cash: Mapped[Decimal] = mapped_column(Money, nullable=False)
    difference: Mapped[Decimal] = mapped_column(Money, nullable=False, comment="counted - expected")
    by_mode: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, comment="Collections, refunds and expenses by mode, as decimal strings"
    )
    difference_reason: Mapped[str | None] = mapped_column(String(REASON_LEN))
    reopen_reason: Mapped[str | None] = mapped_column(String(REASON_LEN))
    reopened_by: Mapped[int | None] = mapped_column(BigInteger, _fk("app_user"))
    reopened_at: Mapped[datetime | None] = mapped_column()

    __table_args__ = table_args(
        "day_close",
        "Added (F-11; Master PRD §12 4.13)",
        CheckConstraint(_in("status", CLOSE_STATUSES), name="status"),
        CheckConstraint(_in("opening_source", OPENING_SOURCES), name="opening_source"),
        CheckConstraint(
            _not_negative("opening_cash", "collected", "refunded", "expenses", "counted_cash"),
            name="amounts_not_negative",
        ),
        CheckConstraint("difference = 0 OR difference_reason IS NOT NULL", name="difference_reason"),
        CheckConstraint(
            _together(f"status = '{REOPENED}'", "reopen_reason", "reopened_by", "reopened_at"),
            name="reopened_together",
        ),
    )


class DocumentPrint(CoreColumns, BranchScoped, LegacyTrace, Base):
    """One copy of a print: who, what (kind and record id), when and why; copy 1 is the original, every
    later copy is DUPLICATE (REQ-PRT-008). Holds no value of the document."""

    __tablename__ = "document_print"

    document_kind: Mapped[str] = mapped_column(String(30), nullable=False)
    document_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    copy_number: Mapped[int] = mapped_column(Integer, nullable=False)
    purpose: Mapped[str] = mapped_column(String(10), nullable=False, comment="print or download")

    __table_args__ = table_args(
        "document_print",
        "Added (F-11; REQ-PRT-008)",
        CheckConstraint(_in("document_kind", DOCUMENT_KINDS), name="document_kind"),
        CheckConstraint(_in("purpose", PURPOSES), name="purpose"),
        CheckConstraint("copy_number >= 1", name="copy_number_range"),
    )


Index(
    "uq_bill_consultation_visit",
    Bill.visit_id,
    unique=True,
    postgresql_where=text(f"kind = 'consultation' AND status <> '{rules.CANCELLED}' AND is_active"),
)
Index("ix_bill_patient_date", Bill.patient_id, Bill.bill_date)
Index("ix_bill_branch_date", Bill.branch_id, Bill.bill_date)
Index("ix_bill_visit_id", Bill.visit_id)
Index(
    "ix_bill_open",
    Bill.branch_id,
    Bill.bill_date,
    postgresql_where=text(f"status IN ('{rules.UNPAID}', '{rules.PART_PAID}')"),
)
Index("ix_bill_line_bill_id", BillLine.bill_id)
Index("ix_bill_line_journey_id", BillLine.journey_id)
Index("ix_bill_line_procedure_master_id", BillLine.procedure_master_id)
Index("ix_payment_patient_id", Payment.patient_id)
Index("ix_payment_branch_paid_on", Payment.branch_id, Payment.paid_on)
Index("ix_refund_branch_refunded_on", Refund.branch_id, Refund.refunded_on)
Index("ix_expense_branch_spent_on", Expense.branch_id, Expense.spent_on)
Index(
    "uq_day_close_branch_date",
    DayClose.branch_id,
    DayClose.business_date,
    unique=True,
    postgresql_where=text(f"status = '{CLOSED}'"),
)
Index("ix_day_close_branch_date", DayClose.branch_id, DayClose.business_date)
Index(
    "uq_document_print_copy",
    DocumentPrint.organisation_id,
    DocumentPrint.document_kind,
    DocumentPrint.document_id,
    DocumentPrint.copy_number,
    unique=True,
)

sources(
    Bill,
    bill_number=f"{BILLS}.billid",
    patient_id=f"{BILLS}.pid",
    visit_id=f"{BILLS}.opno",
    doctor_id=f"{BILLS}.docid",
    bill_date=f"{BILLS}.billdate",
    bill_category_id=f"{BILLS}.billtype",
    kind=f"{BILLS}.billtype",
    gross=f"{BILLS}.totamt",
    discount=f"{BILLS}.discamt",
    taxable=f"{BILLS}.taxablamt",
    net=f"{BILLS}.finalamt",
    cgst=f"{BILLS}.cgstamt",
    sgst=f"{BILLS}.sgstamt",
    cess=f"{BILLS}.cessamt",
    status=f"{BILLS}.pmode (by the payments received)",
    settled_by=f"{BILLS}.settledby",
    settled_at=f"{BILLS}.settledon",
    branch_id=f"{BILLS}.branchid",
    **{c: ADDED for c in ("billed_at", "department_id", "payment_head_id", "igst", "round_off", "total",
                          "allocated_amount", "refunded_amount", "edited_by", "edited_at", "edit_count",
                          "cancel_reason", "cancelled_by", "cancelled_at", "origin")},
)  # fmt: skip
sources(
    BillLine,
    bill_id=f"{LINES}.billid",
    procedure_master_id=f"{LINES}.tid",
    doctor_id=f"{LINES}.docid",
    item_name=f"{LINES}.tname",
    hsn_sac=f"{LINES}.hsncode",
    clinical_type=f"{LINES}.type",
    rate=f"{LINES}.rate",
    discount=f"{LINES}.discamt",
    gross=f"{LINES}.rate",
    taxable=f"{LINES}.aftrdiscount",
    amount=f"{LINES}.total",
    cgst_pct=f"{LINES}.cgstper",
    sgst_pct=f"{LINES}.sgstper",
    cgst=f"{LINES}.cgstamt",
    sgst=f"{LINES}.sgstamt",
    corporate_discount_id=f"{LINES}.corpdisname",
    corporate_discount_name=f"{LINES}.corpdisname",
    discount_pct=f"{LINES}.corpdisper",
    cess_pct=f"{BILLS}.cessper",
    cess=f"{BILLS}.cessamt",
    branch_id=f"{LINES}.branchid",
    **{c: ADDED for c in ("line_no", "item_kind", "tax_rate_id", "igst_pct", "entry_mode", "quantity",
                          "igst", "comment", "journey_id")},
)  # fmt: skip
sources(BillVersion, **{c: ADDED for c in ("bill_id", "number", "snapshot", "reason", "branch_id")})
sources(
    Payment,
    receipt_number=f"{PAYMENTS}.transid",
    patient_id=f"{PAYMENTS}.patsupid",
    paid_at=f"{PAYMENTS}.paymentdate",
    paid_on=f"{PAYMENTS}.paymentdate",
    amount=f"{PAYMENTS}.credit",
    note=f"{PAYMENTS}.description",
    branch_id=f"{PAYMENTS}.branchid",
    allocated_amount=ADDED,
    origin=ADDED,
)
sources(
    PaymentModeLine,
    payment_mode_id=f"{PAYMENTS}.mode",
    reference=f"{PAYMENTS}.cardno",
    amount=f"{PAYMENTS}.credit",
    payment_id=ADDED,
    branch_id=f"{PAYMENTS}.branchid",
)
sources(
    PaymentAllocation,
    bill_id=f"{PAYMENTS}.billno",
    payment_id=ADDED,
    amount=f"{PAYMENTS}.credit",
    allocated_on=f"{PAYMENTS}.paymentdate",
    branch_id=f"{PAYMENTS}.branchid",
)
sources(
    Refund,
    **{c: ADDED for c in ("bill_id", "patient_id", "refund_number", "refunded_at", "refunded_on", "amount",
                          "payment_mode_id", "reference", "reason", "approved_by", "branch_id")},
)  # fmt: skip
sources(
    Expense,
    **{c: ADDED for c in ("expense_head_id", "spent_on", "amount", "payment_mode_id", "note",
                          "deactivate_reason", "branch_id")},
)  # fmt: skip
sources(
    DayClose,
    **{c: ADDED for c in ("business_date", "status", "opening_cash", "opening_source", "collected",
                          "refunded", "expenses", "expected_cash", "counted_cash", "difference", "by_mode",
                          "difference_reason", "reopen_reason", "reopened_by", "reopened_at", "branch_id")},
)  # fmt: skip
sources(
    DocumentPrint,
    **{c: ADDED for c in ("document_kind", "document_id", "copy_number", "purpose", "branch_id")},
)
