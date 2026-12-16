"""Setting values and number series (F-03-T01; tech spec #19 Contracts; REQ-SET-001, REQ-REG-002).

- ``SettingValue``: a value the clinic set for one setting, for the organisation or one branch,
  role or user. A value that is not set uses the registry default. Resetting deactivates the row
  (inv#5); setting a value again reuses it.
- ``NumberSeries`` and ``NumberSeriesCounter``: the number series of Master PRD §11 Numbering and
  their last numbers per period. The engine that issues numbers comes with F-03-T03; F-05 loads the
  current application's last numbers (by legacy key).
"""

from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, SmallInteger, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CoreColumns, LegacyTrace, OrgScoped, legacy_index

SCOPES = ("organisation", "branch", "role", "user")
RESET_RULES = ("never", "financial_year")

# Exactly the target of the scope is set. A branch-scoped setting may also hold one
# organisation-wide value (no branch), which every branch without its own value uses.
_TARGET_MATCHES_SCOPE = (
    "(scope = 'organisation' AND branch_id IS NULL AND role_id IS NULL AND user_id IS NULL)"
    " OR (scope = 'branch' AND role_id IS NULL AND user_id IS NULL)"
    " OR (scope = 'role' AND role_id IS NOT NULL AND branch_id IS NULL AND user_id IS NULL)"
    " OR (scope = 'user' AND user_id IS NOT NULL AND branch_id IS NULL AND role_id IS NULL)"
)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


class SettingValue(CoreColumns, OrgScoped, LegacyTrace, Base):
    """A setting value set by the clinic (the default comes from the settings registry)."""

    __tablename__ = "setting_value"

    key: Mapped[str] = mapped_column(
        String(100), nullable=False, comment="Registry key, e.g. security.lockout_attempts"
    )
    scope: Mapped[str] = mapped_column(
        String(12), nullable=False, comment="organisation, branch, role or user"
    )
    branch_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("branch.id", ondelete="RESTRICT"))
    role_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("role.id", ondelete="RESTRICT"))
    user_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("app_user.id", ondelete="RESTRICT"))
    value: Mapped[Any] = mapped_column(JSONB, nullable=False, comment="The value as JSON")

    __table_args__ = (
        CheckConstraint(_in("scope", SCOPES), name="scope"),
        CheckConstraint(_TARGET_MATCHES_SCOPE, name="scope_target"),
        UniqueConstraint(
            "organisation_id", "key", "branch_id", "role_id", "user_id", postgresql_nulls_not_distinct=True
        ),
        Index("ix_setting_value_organisation_id_key", "organisation_id", "key"),
        legacy_index("setting_value"),
    )


class NumberSeries(CoreColumns, OrgScoped, LegacyTrace, Base):
    """A number series (patient, bill per category, receipt, purchase, item and employee code)."""

    __tablename__ = "number_series"

    branch_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("branch.id", ondelete="RESTRICT"),
        comment="Empty for an organisation-wide series",
    )
    key: Mapped[str] = mapped_column(
        String(60), nullable=False, comment="e.g. patient, receipt, bill.<category>"
    )
    pattern: Mapped[str] = mapped_column(
        String(60), nullable=False, comment="Tokens {branch}, {fy} and {number}", info={"source": "Tbl_Codes"}
    )
    padding: Mapped[int] = mapped_column(SmallInteger, nullable=False, comment="Digits of the running number")
    reset_rule: Mapped[str] = mapped_column(String(20), nullable=False, comment="never or financial_year")

    __table_args__ = (
        CheckConstraint(_in("reset_rule", RESET_RULES), name="reset_rule"),
        CheckConstraint("padding BETWEEN 0 AND 12", name="padding"),
        UniqueConstraint("organisation_id", "branch_id", "key", postgresql_nulls_not_distinct=True),
        legacy_index("number_series"),
    )


class NumberSeriesCounter(CoreColumns, OrgScoped, Base):
    """The last number issued in a series for one period (one financial year, or for ever)."""

    __tablename__ = "number_series_counter"
    # One row change per issued number would flood the log; raises are audited as events.
    __audited__ = False

    series_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("number_series.id", ondelete="RESTRICT"), nullable=False
    )
    period: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        server_default="",
        comment="Financial year such as 2026-27; empty for never",
    )
    last_number: Mapped[int] = mapped_column(
        BigInteger, nullable=False, server_default="0", info={"source": "Tbl_Codes"}
    )

    __table_args__ = (
        CheckConstraint("last_number >= 0", name="last_number"),
        UniqueConstraint("series_id", "period"),
    )
