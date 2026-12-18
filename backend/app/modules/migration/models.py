"""Migration records (F-05-T03; PRD #36 req. 4; tech spec #36 §Contracts).

- ``migration_run``: one row per run (kind, status, operator, times, counts and issues). Counts and
  issues hold table names, legacy keys, new record ids and rule codes only (REQ-MIG-110).
- ``migration_map``: which new record a source row became (legacy table and key -> target). The
  key column is ``legacy_key`` rather than ``legacy_id``: one source row may become several
  records (``tbl_Hospital`` -> organisation and branch), so it is unique together with the target
  table, not on its own like the legacy trace of a business table.
- ``migration_value_map``: an old free-text value -> a new master value, reviewed by the clinic.
- ``legacy_record``: every source row read, without its secret columns (REQ-MIG-112); read-only.
- ``master_review_signoff``: the clinic's sign-off of the master review (F-05-T07).
"""

from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, Boolean, CheckConstraint, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CoreColumns, LegacyTrace, OrgScoped

RUN_KINDS = ("trial", "dry", "final")
RUN_STATUSES = ("running", "succeeded", "stopped", "failed", "rolled_back")
# Value-map kinds (tech spec #36 req. 7); each has an F-02 or F-04 home, built by the loaders (T2, T3).
VALUE_MAP_KINDS = (
    "payment_mode",
    "gender",
    "bill_category",
    "appointment_type",
    "purchase_type",
    "referral_source",
    "bill_series",
    "role_template",
    "treatment_category",
)
# Kinds whose old values must each be mapped to a value: "not a value" is refused for them, and an
# entry left so still keeps the review open (Product Owner decision at F-05 Verify: a bill counter
# left out would break the numbering, a user type left out would leave its role without a template).
MUST_MAP_KINDS = ("bill_series", "role_template")
PROPOSED_BY = ("rule", "created", "none")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _fk(table: str) -> Any:
    return ForeignKey(f"{table}.id", ondelete="RESTRICT")


class MigrationRun(CoreColumns, OrgScoped, Base):
    """One migration run: kind, outcome and counts (no names or clinical text)."""

    __tablename__ = "migration_run"

    kind: Mapped[str] = mapped_column(String(10), nullable=False, comment="trial, dry or final")
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    operator_id: Mapped[int] = mapped_column(BigInteger, _fk("app_user"), nullable=False)
    source_label: Mapped[str | None] = mapped_column(
        String(150), comment="The operator's label for the source copy; never the connection"
    )
    started_at: Mapped[datetime] = mapped_column(nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column()
    stop_reason: Mapped[str | None] = mapped_column(String(300), comment="Table and column names only")
    inventory: Mapped[dict[str, Any] | None] = mapped_column(JSONB, comment="Source table -> rows, class")
    counts: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, comment="Per source table and value-map kind"
    )
    issues: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSONB, comment="table, legacy_id, target_table, target_id, rule, field"
    )
    masters_changed: Mapped[bool] = mapped_column(Boolean, server_default="false", nullable=False)

    __table_args__ = (
        CheckConstraint(_in("kind", RUN_KINDS), name="kind"),
        CheckConstraint(_in("status", RUN_STATUSES), name="status"),
    )


class MigrationMap(CoreColumns, OrgScoped, Base):
    """Which new record a source row became; written with the target row by ``upsert_by_legacy``."""

    __tablename__ = "migration_map"
    __audited__ = False  # a mechanical index; the run is audited by event

    legacy_source: Mapped[str] = mapped_column(String(30), nullable=False)
    legacy_table: Mapped[str] = mapped_column(String(60), nullable=False)
    legacy_key: Mapped[str] = mapped_column(String(64), nullable=False)
    target_table: Mapped[str] = mapped_column(String(60), nullable=False)
    target_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    first_run_id: Mapped[int] = mapped_column(BigInteger, _fk("migration_run"), nullable=False)
    last_run_id: Mapped[int] = mapped_column(BigInteger, _fk("migration_run"), nullable=False)

    __table_args__ = (
        Index(
            "uq_migration_map_source_row",
            "organisation_id",
            "legacy_source",
            "legacy_table",
            "legacy_key",
            "target_table",
            unique=True,
        ),
        Index("ix_migration_map_target", "organisation_id", "target_table", "target_id"),
    )


class MigrationValueMap(CoreColumns, OrgScoped, Base):
    """An old free-text value of the source and the master value it maps to (REQ-MD-005)."""

    __tablename__ = "migration_value_map"

    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    source: Mapped[str] = mapped_column(String(120), nullable=False, comment="table.column of the source")
    old_value: Mapped[str] = mapped_column(Text, nullable=False)
    old_value_key: Mapped[str] = mapped_column(Text, nullable=False, comment="Trimmed and case-folded")
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, comment="Source rows carrying it")
    target_table: Mapped[str] = mapped_column(String(60), nullable=False)
    target_id: Mapped[int | None] = mapped_column(BigInteger)
    not_a_value: Mapped[bool] = mapped_column(Boolean, server_default="false", nullable=False)
    proposed_by: Mapped[str] = mapped_column(String(10), nullable=False)
    reviewed_by: Mapped[int | None] = mapped_column(BigInteger, _fk("app_user"))
    reviewed_at: Mapped[datetime | None] = mapped_column()

    __table_args__ = (
        CheckConstraint(_in("kind", VALUE_MAP_KINDS), name="kind"),
        CheckConstraint(_in("proposed_by", PROPOSED_BY), name="proposed_by"),
        Index("uq_migration_value_map_key", "organisation_id", "kind", "old_value_key", unique=True),
    )


class LegacyRecord(CoreColumns, OrgScoped, LegacyTrace, Base):
    """A source row kept whole, without its secret columns (REQ-MIG-112). Written only by the engine."""

    __tablename__ = "legacy_record"
    __audited__ = False  # the run event records the counts

    run_id: Mapped[int] = mapped_column(BigInteger, _fk("migration_run"), nullable=False)
    patient_id: Mapped[int | None] = mapped_column(
        BigInteger, comment="STUB(F-06): the linked patient, filled by F-22"
    )
    data: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, comment="The source row without secret columns; decimals and dates as text"
    )


class MasterReviewSignoff(CoreColumns, OrgScoped, Base):
    """The clinic's sign-off of the master review; the active row is the current one."""

    __tablename__ = "master_review_signoff"

    run_id: Mapped[int] = mapped_column(BigInteger, _fk("migration_run"), nullable=False)
    signed_by: Mapped[int] = mapped_column(BigInteger, _fk("app_user"), nullable=False)
    signed_at: Mapped[datetime] = mapped_column(nullable=False)
    cleared_at: Mapped[datetime | None] = mapped_column()
    cleared_by_run_id: Mapped[int | None] = mapped_column(BigInteger, _fk("migration_run"))
    cleared_by_user_id: Mapped[int | None] = mapped_column(BigInteger, _fk("app_user"))

    __table_args__ = (
        # At most one active sign-off per organisation, whatever two requests do at once (review
        # #41 F2).
        Index(
            "uq_master_review_signoff_active",
            "organisation_id",
            unique=True,
            postgresql_where=text("is_active"),
        ),
    )
