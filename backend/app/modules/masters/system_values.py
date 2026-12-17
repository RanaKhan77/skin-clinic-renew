"""Locked values (F-04-T1; PRD #25 req. 1; tech spec #25 Open architecture decision 3).

``ensure_system_values`` gives an organisation each value the catalogue declares as needed by the
system, once. Run by ``bootstrap``, ``seed-synthetic`` and ``sync-permissions``; running it again
changes nothing. A value the organisation already typed under the same name (without regard to
case) is taken over and locked instead of added a second time.
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.masters.catalogue import MASTERS


def ensure_system_values(db: Session, organisation_id: int) -> int:
    """Create or lock the organisation's missing system values; returns how many changed."""
    changed = 0
    for mdef in MASTERS.values():
        model = mdef.model
        for system_code, name in mdef.system_values:
            of_org = model.organisation_id == organisation_id
            if db.scalar(select(model.id).where(of_org, model.system_code == system_code)) is not None:
                continue
            typed = db.scalar(
                select(model).where(
                    of_org, func.lower(model.name) == name.lower(), model.system_code.is_(None)
                )
            )
            if typed is not None:
                typed.system_code = system_code
                typed.is_active = True
            else:
                db.add(
                    model(organisation_id=organisation_id, name=name, system_code=system_code, is_active=True)
                )
            changed += 1
    if changed:
        db.flush()
    return changed
