"""In-app notifications under the bell (F-21-T01; REQ-NTF-001, Master PRD §9).

One row per recipient. Organisation- and branch-scoped like every business row; a user sees only
their own. Not written to the audit log: a notification and its read mark are a message to one
user, not a change to clinic data, and every event that raises one is audited by its own feature.
Notifications are never migrated from the current application, so the table has no legacy trace.
"""

from datetime import datetime

from sqlalchemy import BigInteger, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, BranchScoped, CoreColumns

TITLE_LEN = 300
LINK_LEN = 300


class Notification(CoreColumns, BranchScoped, Base):
    __tablename__ = "notification"
    __audited__ = False

    recipient_user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("app_user.id", ondelete="RESTRICT"), nullable=False
    )
    kind: Mapped[str] = mapped_column(
        String(40), nullable=False, comment="A code of app.modules.notifications.kinds.KINDS"
    )
    title: Mapped[str] = mapped_column(String(TITLE_LEN), nullable=False)
    record_table: Mapped[str | None] = mapped_column(String(60), comment="Table of the record it is about")
    record_id: Mapped[str | None] = mapped_column(String(64))
    link: Mapped[str | None] = mapped_column(
        String(LINK_LEN), comment="Screen path inside the application that opens the record"
    )
    read_at: Mapped[datetime | None] = mapped_column(comment="When the recipient marked it read")

    __table_args__ = (Index("ix_notification_recipient", "recipient_user_id", "read_at", "created_at"),)
