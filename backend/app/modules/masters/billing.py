"""Bill categories and their number series (F-04-T1; PRD #25 req. 4; tech spec #25 Open
architecture decision 5).

Every active branch holds the series ``bill.<code>`` of every active bill category: a category
added or reactivated gets it on each active branch, and a branch added later gets every active
category's (called from F-02's branch create). F-03's engine creates each series once and keeps
refusing a bill series that was never created.
"""

from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.masters.models.lists import BillCategory
from app.modules.org.models import Branch
from app.modules.settings.numbering import BILL_PREFIX, ensure_series
from app.modules.settings.service import get_setting


def local_today(db: Session, organisation_id: int) -> date:
    """Today in the organisation's time zone (setting ``org.time_zone``)."""
    zone = str(get_setting("org.time_zone", organisation_id=organisation_id, db=db))
    return datetime.now(ZoneInfo(zone)).date()


def ensure_bill_series(db: Session, category: Any) -> None:
    """The bill series of ``category`` on every active branch of its organisation."""
    branch_ids = db.scalars(
        select(Branch.id).where(
            Branch.organisation_id == category.organisation_id, Branch.is_active.is_(True)
        )
    )
    for branch_id in branch_ids.all():
        ensure_series(
            db,
            organisation_id=category.organisation_id,
            branch_id=branch_id,
            key=f"{BILL_PREFIX}{category.code}",
        )


def ensure_bill_series_for_branch(db: Session, organisation_id: int, branch_id: int) -> None:
    """Every active bill category's series on a branch (a branch created after its categories)."""
    codes = db.scalars(
        select(BillCategory.code).where(
            BillCategory.organisation_id == organisation_id, BillCategory.is_active.is_(True)
        )
    )
    for code in codes.all():
        ensure_series(db, organisation_id=organisation_id, branch_id=branch_id, key=f"{BILL_PREFIX}{code}")
