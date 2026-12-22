"""Simple lists (F-04-T1; PRD #25 req. 4, 5, 8; tech spec #25 §Contracts, Open architecture
decisions 2 and 3).

One table per list with the ``SimpleList`` columns: an optional code, a name, an order and the
``system_code`` of a value the system needs (locked: never deactivated or renamed). Names and codes
are unique per organisation without regard to case; a system code once per organisation.
"""

from typing import Any

from sqlalchemy import Boolean, CheckConstraint, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import CODE_LEN, NAME_LEN, Base, CoreColumns, LegacyTrace, OrgScoped, legacy_index

SYSTEM_CODE_LEN = 30
# The bill series key ``bill.<code>`` (F-03 ``numbering.bill_series``) depends on this pattern.
BILL_CODE_PATTERN = r"^[A-Za-z0-9_-]{1,20}$"


class SimpleList(CoreColumns, OrgScoped, LegacyTrace):
    code: Mapped[str | None] = mapped_column(String(CODE_LEN), comment="Optional short code")
    name: Mapped[str] = mapped_column(String(NAME_LEN), nullable=False)
    sort_order: Mapped[int | None] = mapped_column(Integer, comment="Order in pickers; empty sorts last")
    system_code: Mapped[str | None] = mapped_column(
        String(SYSTEM_CODE_LEN), comment="Set on a value the system needs: locked"
    )


def table_args(table: str, comment: str, *extra: Any) -> tuple[Any, ...]:
    return (*extra, legacy_index(table), {"comment": comment})


def unique_indexes(model: Any, *, code: bool = True, system_code: bool = True) -> None:
    """Per-organisation uniqueness without regard to case (tech spec #25, PRD req. 1)."""
    table = model.__tablename__
    Index(f"uq_{table}_name", model.organisation_id, func.lower(model.name), unique=True)
    if code:
        Index(
            f"uq_{table}_code",
            model.organisation_id,
            func.lower(model.code),
            unique=True,
            postgresql_where=model.code.isnot(None),
        )
    if system_code:
        Index(
            f"uq_{table}_system_code",
            model.organisation_id,
            model.system_code,
            unique=True,
            postgresql_where=model.system_code.isnot(None),
        )


def sources(model: Any, **columns: str) -> None:
    """Name the field of the current application that fills each column (REQ-DM-008)."""
    for column, source in columns.items():
        model.__table__.c[column].info = {**model.__table__.c[column].info, "source": source}


_SHARED_9_13_13 = "No source table: distinct values in the transactions (A.1 9.13.13)"


class PaymentMode(SimpleList, Base):
    """A way of paying (cash, card, UPI, ...). Locked value: cash. F-11 (tech spec #95): whether a payment
    by this mode needs a reference (a card's last four digits, a UPI transaction id)."""

    __tablename__ = "payment_mode"

    needs_reference: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default="false",
        comment="A payment by this mode needs a reference (F-11)",
    )
    __table_args__ = table_args("payment_mode", "Source: distinct Tbl_PaymentDetails.mode (A.1 9.13.13)")


class BillCategory(SimpleList, Base):
    """A bill category; each has the number series ``bill.<code>`` on every active branch."""

    __tablename__ = "bill_category"

    code: Mapped[str] = mapped_column(
        String(CODE_LEN), nullable=False, comment="Bill series key bill.<code>; cannot change"
    )

    __table_args__ = table_args(
        "bill_category",
        _SHARED_9_13_13 + "; Tbl_Codes BillNo* counters become number series",
        CheckConstraint(f"code ~ '{BILL_CODE_PATTERN}'", name="code_pattern"),
    )


class AppointmentType(SimpleList, Base):
    """A kind of appointment. Locked value: consultation. Two flags (F-10; PRD #62 req. 8), never
    matched by name: whether the type must be linked to a journey, and whether its arrival records an
    attended session on the linked journey."""

    __tablename__ = "appointment_type"

    needs_journey: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default="false",
        comment="Appointments of this type must be linked to an Active treatment journey",
    )
    counts_as_session: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default="false",
        comment="An arrival of an appointment of this type, linked to a journey, creates an attended "
        "session on that journey",
    )
    __table_args__ = table_args("appointment_type", _SHARED_9_13_13)


class Gender(SimpleList, Base):
    """A gender offered at registration."""

    __tablename__ = "gender"
    __table_args__ = table_args("gender", _SHARED_9_13_13)


class PurchaseType(SimpleList, Base):
    """A kind of pharmacy purchase."""

    __tablename__ = "purchase_type"
    __table_args__ = table_args("purchase_type", _SHARED_9_13_13)


class EnquirySource(SimpleList, Base):
    """How a patient heard of the clinic."""

    __tablename__ = "enquiry_source"
    __table_args__ = table_args("enquiry_source", "Source: tbl_Enqsource; legacy_id <- enqsourceid")


class CallOutcome(SimpleList, Base):
    """The outcome reception logs for a follow-up call (F-16; decision 7910169204 on #106, decision 4): a
    list the clinic edits; it starts with No answer, Will call back, Booked, Not interested and Wrong
    number (``catalogue``'s starting values)."""

    __tablename__ = "call_outcome"
    __table_args__ = table_args("call_outcome", "Added (F-16); the current application has no such list")


for _model in (PaymentMode, BillCategory, AppointmentType, Gender, PurchaseType, EnquirySource, CallOutcome):
    unique_indexes(_model)

sources(PaymentMode, name="Tbl_PaymentDetails.mode (distinct values)")
sources(EnquirySource, name="tbl_Enqsource.enqsourcename")
sources(AppointmentType, needs_journey="(added)", counts_as_session="(added)")
sources(PaymentMode, needs_reference="(added)")
