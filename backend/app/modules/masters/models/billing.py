"""Billing-side masters (F-04-T1; Master PRD F-04-T03, F-04-T04; PRD #25 req. 4 and 5; Appendix A.1
9.13.7 and 9.13.8; the expense heads of F-11-T1, A.1 9.13.12; tech spec #25 §Contracts tables 7 to 10).

Money is ``numeric(12,2)`` and rates and percentages ``numeric(7,3)`` (inv#10).
"""

from datetime import date
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, Date, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import NAME_LEN, Base, CoreColumns, LegacyTrace, Money, OrgScoped, Rate
from app.modules.masters.models.lists import SimpleList, sources, table_args, unique_indexes

COMMISSION_TYPES = ("percent", "amount")
_PCT = "BETWEEN 0 AND 100"


class GstRate(SimpleList, Base):
    """A GST rate offered on items; ``name`` is its display text (for example 18%)."""

    __tablename__ = "gst_rate"

    percent: Mapped[Decimal] = mapped_column(Rate, nullable=False)

    __table_args__ = table_args(
        "gst_rate",
        "Source: Tbl_GSTper; status -> is_active",
        UniqueConstraint("organisation_id", "percent"),
        CheckConstraint(f"percent {_PCT}", name="percent_range"),
    )


class TaxRate(CoreColumns, OrgScoped, LegacyTrace, Base):
    """A tax type (Medical, Cosmetic, cess) with its GST split and validity."""

    __tablename__ = "tax_rate"

    name: Mapped[str] = mapped_column(String(NAME_LEN), nullable=False)
    cgst_pct: Mapped[Decimal] = mapped_column(Rate, nullable=False, server_default="0")
    sgst_pct: Mapped[Decimal] = mapped_column(Rate, nullable=False, server_default="0")
    igst_pct: Mapped[Decimal] = mapped_column(
        Rate, nullable=False, server_default="0", comment="Purchases from other states (added)"
    )
    is_cess: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default="false",
        comment="Cess type: kept on old records, offered only while billing.cess_on_new_bills is on",
    )
    valid_from: Mapped[date | None] = mapped_column(Date, comment="Empty: from the start (added)")
    valid_to: Mapped[date | None] = mapped_column(Date, comment="Empty: no end (added)")

    __table_args__ = table_args(
        "tax_rate",
        "Source: Tbl_Tax; status, addedby, addedon -> is_active, created_by, created_at",
        CheckConstraint(f"cgst_pct {_PCT}", name="cgst_range"),
        CheckConstraint(f"sgst_pct {_PCT}", name="sgst_range"),
        CheckConstraint(f"igst_pct {_PCT}", name="igst_range"),
        CheckConstraint("valid_to IS NULL OR valid_from IS NULL OR valid_to >= valid_from", name="validity"),
    )


class ReferralAgent(CoreColumns, OrgScoped, LegacyTrace, Base):
    """A referral agent and their commission (a percentage or a fixed amount)."""

    __tablename__ = "referral_agent"

    name: Mapped[str] = mapped_column(String(NAME_LEN), nullable=False)
    agent_type: Mapped[str | None] = mapped_column(String(60))
    address: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(String(30))
    contact_person: Mapped[str | None] = mapped_column(String(NAME_LEN))
    email: Mapped[str | None] = mapped_column(String(NAME_LEN))
    website: Mapped[str | None] = mapped_column(String(NAME_LEN))
    commission_type: Mapped[str | None] = mapped_column(
        String(10), comment="percent or amount; empty: no commission"
    )
    commission_pct: Mapped[Decimal | None] = mapped_column(Rate)
    commission_amount: Mapped[Decimal | None] = mapped_column(Money)

    __table_args__ = table_args(
        "referral_agent",
        "Source: tbl_Agent; status -> is_active",
        CheckConstraint("commission_type IN ('percent', 'amount')", name="commission_type"),
        CheckConstraint(
            "(commission_type IS NULL AND commission_pct IS NULL AND commission_amount IS NULL)"
            " OR (commission_type = 'percent' AND commission_pct IS NOT NULL AND commission_amount IS NULL)"
            " OR (commission_type = 'amount' AND commission_amount IS NOT NULL AND commission_pct IS NULL)",
            name="commission_value",
        ),
        CheckConstraint(f"commission_pct {_PCT}", name="commission_pct_range"),
        CheckConstraint("commission_amount >= 0", name="commission_amount_range"),
    )


class CorporateDiscount(CoreColumns, OrgScoped, LegacyTrace, Base):
    """A corporate discount scheme chosen on procedure lines."""

    __tablename__ = "corporate_discount"

    name: Mapped[str] = mapped_column(String(NAME_LEN), nullable=False)
    percent: Mapped[Decimal] = mapped_column(Rate, nullable=False)

    __table_args__ = table_args(
        "corporate_discount",
        "Source: tbl_CorporateDiscount; legacy_id <- corporateid; doneby, doneon, status -> "
        "created_by, created_at, is_active",
        CheckConstraint(f"percent {_PCT}", name="percent_range"),
    )


class ExpenseHead(SimpleList, Base):
    """A head of the day's petty expenses (F-11; tech spec #95 Expense heads); organisation-wide."""

    __tablename__ = "expense_head"

    type: Mapped[str | None] = mapped_column(String(60), comment="Kind of expense")

    __table_args__ = table_args(
        "expense_head",
        "Source: tbl_ExpenseHead (A.1 9.13.12); legacy_id <- id; branchid archived: heads are "
        "organisation-wide",
    )


unique_indexes(GstRate)
unique_indexes(ExpenseHead)
for _model in (TaxRate, ReferralAgent, CorporateDiscount):
    unique_indexes(_model, code=False, system_code=False)

sources(GstRate, percent="Tbl_GSTper.gstpercent")
sources(ExpenseHead, name="tbl_ExpenseHead.head", type="tbl_ExpenseHead.type")
sources(TaxRate, name="Tbl_Tax.taxtype", cgst_pct="Tbl_Tax.cgstper", sgst_pct="Tbl_Tax.sgstper")
sources(
    ReferralAgent,
    name="tbl_Agent.name",
    agent_type="tbl_Agent.agenttype",
    address="tbl_Agent.address",
    phone="tbl_Agent.contactno",
    contact_person="tbl_Agent.contactperson",
    email="tbl_Agent.email",
    website="tbl_Agent.website",
    commission_type="tbl_Agent.amtper",
    commission_pct="tbl_Agent.compercent (when a percentage)",
    commission_amount="tbl_Agent.compercent (when an amount)",
)
sources(
    CorporateDiscount,
    name="tbl_CorporateDiscount.corporatename",
    percent="tbl_CorporateDiscount.discountpercent",
)
