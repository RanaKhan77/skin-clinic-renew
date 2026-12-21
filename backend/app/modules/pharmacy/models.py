"""Pharmacy stock, purchases, returns, supplier payments and the supplier ledger (F-14-T1 schema;
Master PRD F-14-T01; PRD #86 req. 1 to 8; tech spec #86 §Contracts tables 2 to 11, migration
``f_14_pharmacy_stock``; Master PRD §12 4.11).

Every table belongs to the organisation and a clinic branch (inv#2: ``scoped``), has the shared
columns, ``version`` and the legacy trace (inv#14), and is audited by the session hook (inv#6). Money
is ``numeric(12,2)``, rates and percentages ``numeric(7,3)`` and quantities ``numeric(12,3)``, in the
item's sale unit (inv#10, decision 8). Times are UTC; dates are the branch's. Nothing is deleted
(inv#5): movements, ledger entries and snapshots are append-only; invoices and payments are cancelled
with a reason. A batch's ``quantity`` changes only in ``stock.apply_movement`` and always equals the
sum of its non-historical movements (decision 7). The Stock adjustment reasons master is F-04's
``StockAdjustmentReason``. F-22 loads past purchases, batches, snapshots and the supplier ledger into
these tables through the legacy columns (Master PRD §9.14.8 to 9.14.11).
"""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import (
    NAME_LEN,
    NUMBER_LEN,
    Base,
    BranchScoped,
    CoreColumns,
    LegacyTrace,
    Money,
    Quantity,
    Rate,
)
from app.modules.masters.models.lists import sources, table_args
from app.modules.pharmacy import rules
from app.modules.pharmacy.rules import in_list

ADDED = "(added)"


def _fk(table: str) -> ForeignKey:
    return ForeignKey(f"{table}.id", ondelete="RESTRICT")


def _cancel_columns_together() -> CheckConstraint:
    """A cancelled record carries who, when and why; a saved one none of them."""
    return CheckConstraint(
        f"(status = '{rules.CANCELLED}') = (cancelled_at IS NOT NULL) "
        "AND (cancelled_at IS NULL) = (cancelled_by IS NULL) "
        "AND (cancelled_at IS NULL) = (cancelled_reason IS NULL)",
        name="cancelled_together",
    )


class MedicineBatch(CoreColumns, BranchScoped, LegacyTrace, Base):
    """A batch of one item at one branch: batch number, expiry, rates and the quantity on hand."""

    __tablename__ = "medicine_batch"

    medicine_id: Mapped[int] = mapped_column(BigInteger, _fk("medicine"), nullable=False)
    batch_number: Mapped[str] = mapped_column(
        String(rules.BATCH_NUMBER_LEN), nullable=False, comment="Unique per branch, item and expiry, any case"
    )
    expiry: Mapped[date] = mapped_column(Date, nullable=False)
    purchase_rate: Mapped[Decimal] = mapped_column(
        Money, nullable=False, comment="Of the latest invoice line that raised it; each line keeps its own"
    )
    mrp: Mapped[Decimal] = mapped_column(Money, nullable=False, comment="Of the latest invoice line")
    quantity: Mapped[Decimal] = mapped_column(
        Quantity,
        nullable=False,
        server_default="0",
        comment="On hand, in the sale unit; always the sum of the non-historical movements",
    )
    first_received_on: Mapped[date | None] = mapped_column(
        Date, comment="The branch date of the first inward movement (dead-stock age)"
    )

    __table_args__ = table_args(
        "medicine_batch",
        "Source: Tbl_Godown (A.2 9.14.10; F-22; opening quantity = the physical count, D-37)",
        CheckConstraint("quantity >= 0", name="quantity_not_negative"),
        CheckConstraint("purchase_rate >= 0", name="purchase_rate_range"),
        CheckConstraint("mrp >= 0", name="mrp_range"),
    )


class StockAdjustment(CoreColumns, BranchScoped, LegacyTrace, Base):
    """A stock adjustment of a batch with a reason (signed quantity) and an optional note."""

    __tablename__ = "stock_adjustment"

    medicine_batch_id: Mapped[int] = mapped_column(BigInteger, _fk("medicine_batch"), nullable=False)
    reason_id: Mapped[int] = mapped_column(BigInteger, _fk("stock_adjustment_reason"), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Quantity, nullable=False, comment="Signed: in > 0, out < 0")
    note: Mapped[str | None] = mapped_column(String(rules.NOTE_LEN))

    __table_args__ = table_args(
        "stock_adjustment",
        "Added (F-14)",
        CheckConstraint("quantity <> 0", name="quantity_not_zero"),
    )


class SupplierInvoice(CoreColumns, BranchScoped, LegacyTrace, Base):
    """A supplier invoice (purchase entry) with its totals; corrected only by cancel and re-entry."""

    __tablename__ = "supplier_invoice"

    entry_number: Mapped[str] = mapped_column(
        String(NUMBER_LEN), nullable=False, comment="From the purchase number series"
    )
    supplier_id: Mapped[int] = mapped_column(BigInteger, _fk("supplier"), nullable=False)
    invoice_number: Mapped[str] = mapped_column(
        String(rules.INVOICE_NUMBER_LEN), nullable=False, comment="The supplier's bill number"
    )
    invoice_date: Mapped[date] = mapped_column(Date, nullable=False)
    delivery_number: Mapped[str | None] = mapped_column(String(rules.INVOICE_NUMBER_LEN))
    delivery_date: Mapped[date | None] = mapped_column(Date)
    purchase_type_id: Mapped[int | None] = mapped_column(BigInteger, _fk("purchase_type"))
    gst_mode: Mapped[str | None] = mapped_column(
        String(5), comment="intra (CGST + SGST) or inter (IGST): supplier's state against the branch's"
    )
    gross_total: Mapped[Decimal] = mapped_column(Money, nullable=False)
    discount_total: Mapped[Decimal] = mapped_column(Money, nullable=False)
    taxable_total: Mapped[Decimal] = mapped_column(Money, nullable=False)
    cgst_total: Mapped[Decimal] = mapped_column(Money, nullable=False)
    sgst_total: Mapped[Decimal] = mapped_column(Money, nullable=False)
    igst_total: Mapped[Decimal] = mapped_column(Money, nullable=False)
    freight: Mapped[Decimal] = mapped_column(
        Money, nullable=False, server_default="0", comment="F-14 entry offers none; F-22 loads it"
    )
    round_off: Mapped[Decimal] = mapped_column(Money, nullable=False)
    grand_total: Mapped[Decimal] = mapped_column(Money, nullable=False)
    due_date: Mapped[date | None] = mapped_column(
        Date, comment="Invoice date + the supplier's credit days; empty without a credit period"
    )
    status: Mapped[str] = mapped_column(
        String(rules.STATUS_LEN), nullable=False, server_default=rules.SAVED, comment="saved or cancelled"
    )
    cancelled_at: Mapped[datetime | None] = mapped_column()
    cancelled_by: Mapped[int | None] = mapped_column(BigInteger, _fk("app_user"))
    cancelled_reason: Mapped[str | None] = mapped_column(String(rules.NOTE_LEN))
    notes: Mapped[str | None] = mapped_column(String(rules.NOTE_LEN))

    __table_args__ = table_args(
        "supplier_invoice",
        "Source: Tbl_Purchase (A.2 9.14.9; loaded by F-22)",
        CheckConstraint(in_list("status", rules.STATUSES), name="status"),
        CheckConstraint(in_list("gst_mode", rules.GST_MODES), name="gst_mode"),
        CheckConstraint(
            "gross_total >= 0 AND discount_total >= 0 AND taxable_total >= 0 AND cgst_total >= 0 "
            "AND sgst_total >= 0 AND igst_total >= 0 AND freight >= 0 AND grand_total >= 0",
            name="totals_not_negative",
        ),
        _cancel_columns_together(),
    )


class SupplierInvoiceLine(CoreColumns, BranchScoped, LegacyTrace, Base):
    """A line of a supplier invoice: item, batch, quantities, rates, discount and GST (snapshots)."""

    __tablename__ = "supplier_invoice_line"

    supplier_invoice_id: Mapped[int] = mapped_column(BigInteger, _fk("supplier_invoice"), nullable=False)
    line_no: Mapped[int] = mapped_column(Integer, nullable=False)
    medicine_id: Mapped[int] = mapped_column(BigInteger, _fk("medicine"), nullable=False)
    medicine_batch_id: Mapped[int] = mapped_column(BigInteger, _fk("medicine_batch"), nullable=False)
    item_name: Mapped[str] = mapped_column(
        String(NAME_LEN), nullable=False, comment="The item's name at entry (snapshot)"
    )
    hsn_code: Mapped[str | None] = mapped_column(String(rules.HSN_LEN), comment="At entry (snapshot)")
    quantity: Mapped[Decimal] = mapped_column(Quantity, nullable=False, comment="In the sale unit")
    free_quantity: Mapped[Decimal] = mapped_column(Quantity, nullable=False, server_default="0")
    rate: Mapped[Decimal] = mapped_column(Money, nullable=False, comment="Purchase rate (PTR) per sale unit")
    mrp: Mapped[Decimal] = mapped_column(Money, nullable=False)
    discount_pct: Mapped[Decimal] = mapped_column(Rate, nullable=False, server_default="0")
    discount_amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    taxable: Mapped[Decimal] = mapped_column(Money, nullable=False)
    gst_pct: Mapped[Decimal] = mapped_column(Rate, nullable=False, comment="The item's GST rate at entry")
    cgst: Mapped[Decimal] = mapped_column(Money, nullable=False)
    sgst: Mapped[Decimal] = mapped_column(Money, nullable=False)
    igst: Mapped[Decimal] = mapped_column(Money, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Money, nullable=False, comment="Taxable + tax")

    __table_args__ = table_args(
        "supplier_invoice_line",
        "Source: Tbl_PurchaseDetails (A.2 9.14.9; loaded by F-22)",
        CheckConstraint("quantity > 0", name="quantity_range"),
        CheckConstraint("free_quantity >= 0", name="free_quantity_range"),
        CheckConstraint("rate >= 0 AND mrp >= 0", name="rates_not_negative"),
        CheckConstraint("discount_pct BETWEEN 0 AND 100", name="discount_pct_range"),
        CheckConstraint("gst_pct >= 0", name="gst_pct_range"),
        CheckConstraint(
            "discount_amount >= 0 AND taxable >= 0 AND cgst >= 0 AND sgst >= 0 AND igst >= 0 AND amount >= 0",
            name="amounts_not_negative",
        ),
        CheckConstraint("line_no >= 1", name="line_no_range"),
    )


class PurchaseReturn(CoreColumns, BranchScoped, LegacyTrace, Base):
    """A quantity of a batch returned to the supplier it was bought from (a debit note)."""

    __tablename__ = "purchase_return"

    return_number: Mapped[str] = mapped_column(
        String(NUMBER_LEN), nullable=False, comment="From the purchase_return number series"
    )
    supplier_id: Mapped[int] = mapped_column(BigInteger, _fk("supplier"), nullable=False)
    supplier_invoice_id: Mapped[int] = mapped_column(BigInteger, _fk("supplier_invoice"), nullable=False)
    supplier_invoice_line_id: Mapped[int] = mapped_column(
        BigInteger, _fk("supplier_invoice_line"), nullable=False
    )
    medicine_batch_id: Mapped[int] = mapped_column(BigInteger, _fk("medicine_batch"), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Quantity, nullable=False)
    rate: Mapped[Decimal] = mapped_column(
        Money, nullable=False, comment="Average net rate per unit, bought and free (after discount)"
    )
    taxable: Mapped[Decimal] = mapped_column(Money, nullable=False)
    cgst: Mapped[Decimal] = mapped_column(Money, nullable=False)
    sgst: Mapped[Decimal] = mapped_column(Money, nullable=False)
    igst: Mapped[Decimal] = mapped_column(Money, nullable=False)
    round_off: Mapped[Decimal] = mapped_column(Money, nullable=False)
    total: Mapped[Decimal] = mapped_column(Money, nullable=False, comment="The credit to the supplier")
    applied_amount: Mapped[Decimal] = mapped_column(
        Money,
        nullable=False,
        server_default="0",
        comment="Credit applied to its own invoice; the rest on account",
    )
    reason: Mapped[str] = mapped_column(String(rules.RETURN_REASON_LEN), nullable=False)
    returned_on: Mapped[date] = mapped_column(Date, nullable=False)

    __table_args__ = table_args(
        "purchase_return",
        "Added (F-14)",
        CheckConstraint("quantity > 0", name="quantity_range"),
        CheckConstraint(
            "rate >= 0 AND taxable >= 0 AND cgst >= 0 AND sgst >= 0 AND igst >= 0 AND total >= 0",
            name="amounts_not_negative",
        ),
        CheckConstraint("applied_amount >= 0 AND applied_amount <= total", name="applied_amount_range"),
    )


class SupplierPayment(CoreColumns, BranchScoped, LegacyTrace, Base):
    """A payment to a supplier, applied to one or more invoices; any rest stays on account."""

    __tablename__ = "supplier_payment"

    payment_number: Mapped[str] = mapped_column(
        String(NUMBER_LEN), nullable=False, comment="From the supplier_payment number series"
    )
    supplier_id: Mapped[int] = mapped_column(BigInteger, _fk("supplier"), nullable=False)
    paid_on: Mapped[date] = mapped_column(Date, nullable=False)
    payment_mode_id: Mapped[int] = mapped_column(BigInteger, _fk("payment_mode"), nullable=False)
    reference: Mapped[str | None] = mapped_column(String(rules.REFERENCE_LEN))
    amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    status: Mapped[str] = mapped_column(
        String(rules.STATUS_LEN), nullable=False, server_default=rules.SAVED, comment="saved or cancelled"
    )
    cancelled_at: Mapped[datetime | None] = mapped_column()
    cancelled_by: Mapped[int | None] = mapped_column(BigInteger, _fk("app_user"))
    cancelled_reason: Mapped[str | None] = mapped_column(String(rules.NOTE_LEN))
    notes: Mapped[str | None] = mapped_column(String(rules.NOTE_LEN))

    __table_args__ = table_args(
        "supplier_payment",
        "Source: Tbl_PaymentDetails, supplier rows (A.2 9.14.8; loaded by F-22)",
        CheckConstraint("amount > 0", name="amount_range"),
        CheckConstraint(in_list("status", rules.STATUSES), name="status"),
        _cancel_columns_together(),
    )


class SupplierPaymentAllocation(CoreColumns, BranchScoped, LegacyTrace, Base):
    """The part of a supplier payment applied to one invoice (inactive once the payment is cancelled)."""

    __tablename__ = "supplier_payment_allocation"

    supplier_payment_id: Mapped[int] = mapped_column(BigInteger, _fk("supplier_payment"), nullable=False)
    supplier_invoice_id: Mapped[int] = mapped_column(BigInteger, _fk("supplier_invoice"), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Money, nullable=False)

    __table_args__ = table_args(
        "supplier_payment_allocation",
        "Source: Tbl_PaymentDetails.invoicenos (A.2 9.14.8; loaded by F-22)",
        CheckConstraint("amount > 0", name="amount_range"),
    )


class StockMovement(CoreColumns, BranchScoped, LegacyTrace, Base):
    """One change of a batch's stock (append-only): kind, signed quantity, the quantity after, when,
    who (``created_by``) and exactly one source by kind."""

    __tablename__ = "stock_movement"

    medicine_batch_id: Mapped[int] = mapped_column(BigInteger, _fk("medicine_batch"), nullable=False)
    kind: Mapped[str] = mapped_column(
        String(rules.KIND_LEN),
        nullable=False,
        comment="purchase, purchase_cancel, purchase_return, adjustment, sale, sale_return or opening",
    )
    quantity: Mapped[Decimal] = mapped_column(Quantity, nullable=False, comment="Signed: inward > 0")
    quantity_after: Mapped[Decimal] = mapped_column(
        Quantity, nullable=False, comment="The batch's quantity after"
    )
    moved_at: Mapped[datetime] = mapped_column(nullable=False)
    supplier_invoice_line_id: Mapped[int | None] = mapped_column(BigInteger, _fk("supplier_invoice_line"))
    purchase_return_id: Mapped[int | None] = mapped_column(BigInteger, _fk("purchase_return"))
    stock_adjustment_id: Mapped[int | None] = mapped_column(BigInteger, _fk("stock_adjustment"))
    historical: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default="false",
        comment="F-22's migrated edit history: never changes today's quantity, excluded from the sum",
    )

    __table_args__ = table_args(
        "stock_movement",
        "Added (F-14); F-22 history: Tbl_EditStockHistory, sales, returns (A.2 9.14.7, 9.14.10)",
        CheckConstraint(in_list("kind", rules.MOVEMENT_KINDS), name="kind"),
        CheckConstraint("quantity <> 0", name="quantity_not_zero"),
        CheckConstraint("quantity_after >= 0", name="quantity_after_not_negative"),
        CheckConstraint(
            "historical OR ("
            + " AND ".join(
                f"({in_list('kind', kinds)}) = ({column} IS NOT NULL)"
                for column, kinds in rules.SOURCE_COLUMNS.items()
            )
            + ")",
            name="source_of_kind",
        ),
        CheckConstraint("NOT historical OR legacy_id IS NOT NULL", name="historical_is_legacy"),
    )


class StockSnapshot(CoreColumns, BranchScoped, LegacyTrace, Base):
    """The closing stock of a batch on a day (written by the ``stock-snapshot`` job; append-only)."""

    __tablename__ = "stock_snapshot"

    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False, comment="A branch date")
    medicine_id: Mapped[int] = mapped_column(BigInteger, _fk("medicine"), nullable=False)
    medicine_batch_id: Mapped[int | None] = mapped_column(
        BigInteger, _fk("medicine_batch"), comment="Empty only on a migrated item-level row"
    )
    quantity: Mapped[Decimal] = mapped_column(Quantity, nullable=False)
    value: Mapped[Decimal] = mapped_column(
        Money, nullable=False, comment="Quantity x the batch's purchase rate"
    )

    __table_args__ = table_args(
        "stock_snapshot",
        "Added (F-14); past days from Tbl_StockHistory (A.2 9.14.10) by F-22",
        CheckConstraint("medicine_batch_id IS NOT NULL OR legacy_id IS NOT NULL", name="batch_unless_legacy"),
    )


class SupplierLedger(CoreColumns, BranchScoped, LegacyTrace, Base):
    """An entry of the supplier ledger (append-only): an invoice is a debit; a payment or a return a
    credit; a cancel reverses. Balances are computed on read, never stored."""

    __tablename__ = "supplier_ledger"

    entry_date: Mapped[date] = mapped_column(Date, nullable=False)
    supplier_id: Mapped[int] = mapped_column(BigInteger, _fk("supplier"), nullable=False)
    entry_type: Mapped[str] = mapped_column(
        String(rules.LEDGER_TYPE_LEN),
        nullable=False,
        comment="invoice, invoice_cancel, payment, payment_cancel, return or opening",
    )
    debit: Mapped[Decimal] = mapped_column(Money, nullable=False, server_default="0")
    credit: Mapped[Decimal] = mapped_column(Money, nullable=False, server_default="0")
    supplier_invoice_id: Mapped[int | None] = mapped_column(BigInteger, _fk("supplier_invoice"))
    supplier_payment_id: Mapped[int | None] = mapped_column(BigInteger, _fk("supplier_payment"))
    purchase_return_id: Mapped[int | None] = mapped_column(BigInteger, _fk("purchase_return"))

    __table_args__ = table_args(
        "supplier_ledger",
        "Source: Tbl_SupplierCreditDetails (A.2 9.14.11; F-22; opening = the cutover balance)",
        CheckConstraint(in_list("entry_type", rules.LEDGER_TYPES), name="entry_type"),
        CheckConstraint("(debit > 0 AND credit = 0) OR (credit > 0 AND debit = 0)", name="one_side"),
    )


# Batches: one per branch, item, batch number (any case) and expiry; read by item and expiry.
Index(
    "uq_medicine_batch",
    MedicineBatch.branch_id,
    MedicineBatch.medicine_id,
    func.lower(MedicineBatch.batch_number),
    MedicineBatch.expiry,
    unique=True,
)
Index(
    "ix_medicine_batch_branch_medicine_expiry",
    MedicineBatch.branch_id,
    MedicineBatch.medicine_id,
    MedicineBatch.expiry,
)
Index("ix_medicine_batch_medicine_id", MedicineBatch.medicine_id)
Index("ix_stock_movement_batch_moved", StockMovement.medicine_batch_id, StockMovement.moved_at)
Index("ix_stock_movement_supplier_invoice_line_id", StockMovement.supplier_invoice_line_id)
Index("ix_stock_movement_purchase_return_id", StockMovement.purchase_return_id)
Index("ix_stock_movement_stock_adjustment_id", StockMovement.stock_adjustment_id)
Index("ix_stock_adjustment_batch", StockAdjustment.medicine_batch_id)
Index("ix_stock_adjustment_reason_id", StockAdjustment.reason_id)
Index(
    "uq_stock_snapshot_batch_date", StockSnapshot.medicine_batch_id, StockSnapshot.snapshot_date, unique=True
)
Index("ix_stock_snapshot_branch_date", StockSnapshot.branch_id, StockSnapshot.snapshot_date)
Index("ix_stock_snapshot_medicine_id", StockSnapshot.medicine_id)
# One saved invoice per supplier and invoice number (any case) in the organisation; a cancelled one's
# number may be entered again.
Index(
    "uq_supplier_invoice_number",
    SupplierInvoice.organisation_id,
    SupplierInvoice.supplier_id,
    func.lower(SupplierInvoice.invoice_number),
    unique=True,
    postgresql_where=text(f"status = '{rules.SAVED}'"),
)
Index(
    "uq_supplier_invoice_entry_number",
    SupplierInvoice.organisation_id,
    SupplierInvoice.entry_number,
    unique=True,
)
Index(
    "ix_supplier_invoice_branch_supplier_date",
    SupplierInvoice.branch_id,
    SupplierInvoice.supplier_id,
    SupplierInvoice.invoice_date,
)
Index("ix_supplier_invoice_supplier_id", SupplierInvoice.supplier_id)
Index(
    "uq_supplier_invoice_line_no",
    SupplierInvoiceLine.supplier_invoice_id,
    SupplierInvoiceLine.line_no,
    unique=True,
)
Index("ix_supplier_invoice_line_medicine_id", SupplierInvoiceLine.medicine_id)
Index("ix_supplier_invoice_line_batch", SupplierInvoiceLine.medicine_batch_id)
Index("uq_purchase_return_number", PurchaseReturn.organisation_id, PurchaseReturn.return_number, unique=True)
Index("ix_purchase_return_supplier_invoice_id", PurchaseReturn.supplier_invoice_id)
Index("ix_purchase_return_line", PurchaseReturn.supplier_invoice_line_id)
Index("ix_purchase_return_batch", PurchaseReturn.medicine_batch_id)
Index("ix_purchase_return_supplier_id", PurchaseReturn.supplier_id)
Index(
    "uq_supplier_payment_number", SupplierPayment.organisation_id, SupplierPayment.payment_number, unique=True
)
Index(
    "ix_supplier_payment_branch_supplier_paid",
    SupplierPayment.branch_id,
    SupplierPayment.supplier_id,
    SupplierPayment.paid_on,
)
Index("ix_supplier_payment_supplier_id", SupplierPayment.supplier_id)
Index(
    "uq_supplier_payment_allocation",
    SupplierPaymentAllocation.supplier_payment_id,
    SupplierPaymentAllocation.supplier_invoice_id,
    unique=True,
    postgresql_where=text("is_active"),
)
Index("ix_supplier_payment_allocation_invoice", SupplierPaymentAllocation.supplier_invoice_id)
Index(
    "ix_supplier_ledger_supplier_date",
    SupplierLedger.supplier_id,
    SupplierLedger.entry_date,
    SupplierLedger.id,
)
Index("ix_supplier_ledger_supplier_invoice_id", SupplierLedger.supplier_invoice_id)
Index("ix_supplier_ledger_supplier_payment_id", SupplierLedger.supplier_payment_id)
Index("ix_supplier_ledger_purchase_return_id", SupplierLedger.purchase_return_id)

# Every column names its source (REQ-DM-008): a field of the current application (Master PRD A.2), or
# "(added)" when it has none.
GODOWN = "Tbl_Godown"
PURCHASE = "Tbl_Purchase"
DETAILS = "Tbl_PurchaseDetails"
PAYMENT = "Tbl_PaymentDetails"
CREDIT = "Tbl_SupplierCreditDetails"
STOCK_HISTORY = "Tbl_StockHistory (all columns; A.2 9.14.10)"
EDIT_HISTORY = "Tbl_EditStockHistory (all columns, historical rows; A.2 9.14.10)"

sources(
    MedicineBatch,
    medicine_id=f"{GODOWN}.Ruby_ItemCode",
    batch_number=f"{GODOWN}.Ruby_BatchNo",
    expiry=f"{GODOWN}.Ruby_ExpiryDate",
    purchase_rate=f"{GODOWN}.Ruby_Rate",
    mrp=f"{GODOWN}.Ruby_Mrp",
    quantity=f"{GODOWN}.Ruby_RemainingQuantity (opening = the physical count at cutover, D-37)",
    first_received_on=f"{GODOWN}.Ruby_DoneOn",
    branch_id=f"{GODOWN}.branchid",
)
sources(
    StockAdjustment, medicine_batch_id=ADDED, reason_id=ADDED, quantity=ADDED, note=ADDED, branch_id=ADDED
)
sources(
    SupplierInvoice,
    entry_number=f"{PURCHASE}.Ruby_PurchaseCode (the counter continues, inv#17)",
    supplier_id=f"{PURCHASE}.Ruby_SupplierCode",
    invoice_number=f"{PURCHASE}.Ruby_BillNo",
    invoice_date=f"{PURCHASE}.Ruby_DateOfPurchase",
    delivery_number=f"{PURCHASE}.Ruby_DeliveryNo",
    delivery_date=f"{PURCHASE}.Ruby_DeliveryDate",
    purchase_type_id=f"{PURCHASE}.purchasetype",
    gst_mode=ADDED,
    gross_total=f"{PURCHASE}.Ruby_Total",
    discount_total=f"{PURCHASE}.Ruby_Discount",
    taxable_total=ADDED,
    cgst_total=f"{PURCHASE}.Ruby_Totgst (split by state)",
    sgst_total=f"{PURCHASE}.Ruby_Totgst (split by state)",
    igst_total=f"{PURCHASE}.Ruby_Totgst (split by state)",
    freight=f"{PURCHASE}.Ruby_Charge",
    round_off=ADDED,
    grand_total=f"{PURCHASE}.Ruby_GrandTotal",
    due_date=ADDED,
    status=f"{PURCHASE}.Ruby_Status",
    cancelled_at=ADDED,
    cancelled_by=ADDED,
    cancelled_reason=ADDED,
    notes=ADDED,
    branch_id=f"{PURCHASE}.branchid",
)
sources(
    SupplierInvoiceLine,
    supplier_invoice_id=f"{DETAILS}.Ruby_PurchaseCode",
    line_no=ADDED,
    medicine_id=f"{DETAILS}.Ruby_ItemCode",
    medicine_batch_id=f"{DETAILS}.Ruby_BatchNo (with the item and expiry)",
    item_name=f"{DETAILS}.Ruby_ItemCode (the item's name)",
    hsn_code=ADDED,
    quantity=f"{DETAILS}.Ruby_Quantity",
    free_quantity=ADDED,
    rate=f"{DETAILS}.Ruby_Rate",
    mrp=f"{DETAILS}.Ruby_Mrp",
    discount_pct=f"{DETAILS}.Ruby_Disper",
    discount_amount=ADDED,
    taxable=f"{DETAILS}.Rateafterdis (x quantity)",
    gst_pct=f"{DETAILS}.Ruby_Gstper",
    cgst=f"{DETAILS}.Ruby_Gstamt (split by state)",
    sgst=f"{DETAILS}.Ruby_Gstamt (split by state)",
    igst=f"{DETAILS}.Ruby_Gstamt (split by state)",
    amount=f"{DETAILS}.Ruby_Amount",
    branch_id=f"{DETAILS}.branchid",
)
sources(
    PurchaseReturn,
    **{
        c: ADDED
        for c in (
            "return_number", "supplier_id", "supplier_invoice_id", "supplier_invoice_line_id",
            "medicine_batch_id", "quantity", "rate", "taxable", "cgst", "sgst", "igst", "round_off", "total",
            "applied_amount", "reason", "returned_on", "branch_id",
        )
    },
)  # fmt: skip
sources(
    SupplierPayment,
    payment_number=f"{PAYMENT}.transid",
    supplier_id=f"{PAYMENT}.patsupid",
    paid_on=f"{PAYMENT}.paymentdate",
    payment_mode_id=f"{PAYMENT}.mode",
    reference=f"{PAYMENT}.cardno",
    amount=f"{PAYMENT}.credit, debit",
    status=f"{PAYMENT}.status",
    cancelled_at=ADDED,
    cancelled_by=ADDED,
    cancelled_reason=ADDED,
    notes=f"{PAYMENT}.description",
    branch_id=f"{PAYMENT}.branchid",
)
sources(
    SupplierPaymentAllocation,
    supplier_payment_id=f"{PAYMENT}.id",
    supplier_invoice_id=f"{PAYMENT}.invoicenos",
    amount=f"{PAYMENT}.invoicenos (the amount applied)",
    branch_id=f"{PAYMENT}.branchid",
)
sources(
    StockMovement,
    medicine_batch_id=EDIT_HISTORY,
    kind=ADDED,
    quantity=EDIT_HISTORY,
    quantity_after=EDIT_HISTORY,
    moved_at=EDIT_HISTORY,
    supplier_invoice_line_id=ADDED,
    purchase_return_id=ADDED,
    stock_adjustment_id=ADDED,
    historical=ADDED,
    branch_id=ADDED,
)
sources(
    StockSnapshot,
    snapshot_date=STOCK_HISTORY,
    medicine_id=STOCK_HISTORY,
    medicine_batch_id=ADDED,
    quantity=STOCK_HISTORY,
    value=STOCK_HISTORY,
    branch_id=ADDED,
)
sources(
    SupplierLedger,
    entry_date=f"{CREDIT}.Ruby_Date",
    supplier_id=f"{CREDIT}.Ruby_SupplierCode",
    entry_type=f"{CREDIT}.Ruby_CreditType",
    debit=f"{CREDIT}.Ruby_Debit",
    credit=f"{CREDIT}.Ruby_Credit",
    supplier_invoice_id=f"{CREDIT}.Ruby_PurchaseCode",
    supplier_payment_id=ADDED,
    purchase_return_id=ADDED,
    branch_id=f"{CREDIT}.branchid",
)
