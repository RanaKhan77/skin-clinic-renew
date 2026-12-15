"""Base model and the shared columns every table carries (REQ-DM-001 to REQ-DM-006).

- ``Base``: naming convention for constraints so Alembic names are stable.
- ``CoreColumns``: id, created/updated at and by, is_active, version (optimistic locking, TR-BE-11).
- ``OrgScoped`` / ``BranchScoped``: organisation_id / branch_id (REQ-ACC-004, REQ-ACC-005).
- ``LegacyTrace``: legacy_source, legacy_table, legacy_id, unique together (REQ-DM-005).
- Money, rate and quantity column types (REQ-DM-003). Times are stored in UTC (timestamptz).

Each column can carry ``info={"source": "<table.field of the current application>"}``; the data
dictionary (REQ-DM-008) prints it.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, declared_attr, mapped_column

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

# REQ-DM-003: no floating point for money, rates or quantities.
Money = Numeric(12, 2)
Rate = Numeric(7, 3)
Quantity = Numeric(12, 3)

# REQ-DM-006: minimum text lengths.
NAME_LEN = 150
CODE_LEN = 30
NUMBER_LEN = 30


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map = {Decimal: Money, datetime: DateTime(timezone=True)}

    # Tables written by the audit hook unless they set this to False.
    __audited__ = True
    # Columns whose values never reach the audit log (secrets, REQ-DM-010).
    __audit_masked__: tuple[str, ...] = ()


def _user_fk() -> Any:
    # use_alter: app_user itself carries created_by/updated_by, so the constraint is added after
    # the tables exist.
    return ForeignKey("app_user.id", use_alter=True, ondelete="RESTRICT")


class CoreColumns:
    """REQ-DM-002: id, created/updated at and by, is_active and version on every table."""

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now(), nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true", nullable=False)
    version: Mapped[int] = mapped_column(Integer, server_default="1", nullable=False)

    @declared_attr
    def created_by(cls) -> Mapped[int | None]:
        return mapped_column(BigInteger, _user_fk(), nullable=True)

    @declared_attr
    def updated_by(cls) -> Mapped[int | None]:
        return mapped_column(BigInteger, _user_fk(), nullable=True)

    @declared_attr.directive
    def __mapper_args__(cls) -> dict[str, Any]:
        # Saving an outdated copy raises StaleDataError, returned as 409 (TR-BE-11).
        return {"version_id_col": cls.__table__.c.version}  # type: ignore[attr-defined]


class OrgScoped:
    @declared_attr
    def organisation_id(cls) -> Mapped[int]:
        return mapped_column(
            BigInteger, ForeignKey("organisation.id", ondelete="RESTRICT"), nullable=False, index=True
        )


class BranchScoped(OrgScoped):
    @declared_attr
    def branch_id(cls) -> Mapped[int]:
        return mapped_column(
            BigInteger, ForeignKey("branch.id", ondelete="RESTRICT"), nullable=False, index=True
        )


class LegacyTrace:
    """REQ-DM-005: trace a migrated row back to its source; a repeated run updates, never duplicates."""

    legacy_source: Mapped[str | None] = mapped_column(String(30), nullable=True)
    legacy_table: Mapped[str | None] = mapped_column(String(60), nullable=True)
    legacy_id: Mapped[str | None] = mapped_column(String(64), nullable=True)

    @declared_attr.directive
    def __table_args__(cls) -> tuple[Any, ...]:
        return (legacy_index(cls.__tablename__),)  # type: ignore[attr-defined]


def legacy_index(table_name: str) -> Index:
    """The unique legacy index; models with their own ``__table_args__`` add it explicitly."""
    return Index(f"uq_{table_name}_legacy", "legacy_source", "legacy_table", "legacy_id", unique=True)
