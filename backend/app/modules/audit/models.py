"""Audit log (REQ-AUD-001, TR-BE-14). Append-only: a database trigger refuses update and delete.

Source for migrated rows: Tbl_History (Appendix A, 9.14.12). Those rows are free text, so they fill
``description`` and leave before/after empty; ``origin`` is 'migrated'.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, LegacyTrace, legacy_index


class AuditLog(LegacyTrace, Base):
    __tablename__ = "audit_log"
    __audited__ = False

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    organisation_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("organisation.id"))
    branch_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("branch.id"), info={"source": "Tbl_History.branchid"}
    )
    user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("app_user.id"), info={"source": "Tbl_History.doneby (matched by username)"}
    )
    actor_name: Mapped[str | None] = mapped_column(
        String(150), comment="Name as written in the source when no user matches"
    )
    occurred_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), nullable=False, info={"source": "Tbl_History.doneon"}
    )
    action: Mapped[str] = mapped_column(String(40), nullable=False, info={"source": "Tbl_History.type"})
    table_name: Mapped[str | None] = mapped_column(String(60))
    record_id: Mapped[str | None] = mapped_column(String(64))
    before: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    after: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    description: Mapped[str | None] = mapped_column(Text, info={"source": "Tbl_History.description"})
    reason: Mapped[str | None] = mapped_column(Text, info={"source": "Tbl_History.reason"})
    subject_name: Mapped[str | None] = mapped_column(
        String(150), info={"source": "Tbl_History.username"}, comment="Subject as written in the source"
    )
    origin: Mapped[str] = mapped_column(String(10), nullable=False, server_default="new")
    request_id: Mapped[str | None] = mapped_column(String(40))
    ip_address: Mapped[str | None] = mapped_column(String(45))

    __table_args__ = (
        Index("ix_audit_log_record", "table_name", "record_id"),
        Index("ix_audit_log_org_time", "organisation_id", "occurred_at"),
        # F-21: the activity history searches by user.
        Index("ix_audit_log_org_user_time", "organisation_id", "user_id", "occurred_at"),
        legacy_index("audit_log"),
    )
