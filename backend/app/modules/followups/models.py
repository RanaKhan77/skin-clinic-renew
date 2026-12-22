"""Follow-up calls (F-16; decision 7910169204 on #106, scope 3). The follow-up itself is F-09's
``follow_up`` table (``consultations.models.FollowUp``), which F-16 extends.

A call is logged on one of the four lists: a follow-up, a missed appointment, or a journey with sessions
not booked; exactly one of the three targets is set. Calls are append-only (inv#5): never edited or
deleted. The note is masked in the audit row (inv#21). The table belongs to the organisation and the
target's branch (inv#2), has the shared columns, ``version`` and the legacy trace (inv#14), and is
audited by the session hook (inv#6). There is no patient column: inserting a call takes no key lock on
a patient row that a booking or an arrival holds (lock order, review lessons of 21 December 2026).
"""

from datetime import date, datetime

from sqlalchemy import BigInteger, CheckConstraint, Date, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, BranchScoped, CoreColumns, LegacyTrace
from app.modules.followups.statuses import NOTE_LEN
from app.modules.masters.models.lists import sources, table_args

ADDED = "(added)"


def _fk(table: str) -> ForeignKey:
    return ForeignKey(f"{table}.id", ondelete="RESTRICT")


class FollowUpCall(CoreColumns, BranchScoped, LegacyTrace, Base):
    """One call reception made about a follow-up, a missed appointment or a journey's sessions."""

    __tablename__ = "follow_up_call"
    __audit_masked__ = ("note",)

    follow_up_id: Mapped[int | None] = mapped_column(BigInteger, _fk("follow_up"))
    appointment_id: Mapped[int | None] = mapped_column(
        BigInteger, _fk("appointment"), comment="A missed appointment"
    )
    journey_id: Mapped[int | None] = mapped_column(
        BigInteger, _fk("treatment_journey"), comment="A journey with sessions not booked"
    )
    outcome_id: Mapped[int] = mapped_column(BigInteger, _fk("call_outcome"), nullable=False)
    next_call_on: Mapped[date | None] = mapped_column(Date, comment="The branch's calendar date")
    note: Mapped[str | None] = mapped_column(String(NOTE_LEN))
    called_at: Mapped[datetime] = mapped_column(nullable=False)
    called_by: Mapped[int | None] = mapped_column(BigInteger, _fk("app_user"))

    __table_args__ = table_args(
        "follow_up_call",
        "Added (F-16); append-only",
        CheckConstraint(
            "(follow_up_id IS NOT NULL)::int + (appointment_id IS NOT NULL)::int "
            "+ (journey_id IS NOT NULL)::int = 1",
            name="one_target",
        ),
    )


Index("ix_follow_up_call_follow_up_called_at", FollowUpCall.follow_up_id, FollowUpCall.called_at)
Index("ix_follow_up_call_appointment_called_at", FollowUpCall.appointment_id, FollowUpCall.called_at)
Index("ix_follow_up_call_journey_called_at", FollowUpCall.journey_id, FollowUpCall.called_at)
Index("ix_follow_up_call_outcome_id", FollowUpCall.outcome_id)

sources(
    FollowUpCall,
    **{c: ADDED for c in ("follow_up_id", "appointment_id", "journey_id", "outcome_id", "next_call_on",
                          "note", "called_at", "called_by", "branch_id")},
)  # fmt: skip
