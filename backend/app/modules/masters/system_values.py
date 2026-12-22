"""Locked values (F-04-T1; PRD #25 req. 1; tech spec #25 Open architecture decision 3; extended by F-11-T1,
tech spec #95 Open architecture decision 3).

``ensure_system_values`` gives an organisation each value the catalogue declares as needed by the
system, once. Run by ``bootstrap``, ``seed-synthetic`` and ``sync-permissions``; running it again
changes nothing. A value the organisation already typed is taken over and locked instead of added a
second time: matched by its code where the master requires one (a bill category), else by name
(without regard to case).

F-11: a locked value of a master whose code is required (the bill categories ``consultation`` and
``procedure``) gets its system code as its code, and the master's ``on_activate`` runs for every active
locked value, so each active branch holds its bill series; ``on_activate`` creates only what is missing.

F-16: it also gives a master's unlocked ``starting_values`` (the call outcomes) to an organisation that
has no value of that master at all, so a new organisation gets them at ``bootstrap`` and an existing one
at its next ``sync-permissions``. Once any value exists, nothing is added again: a value the clinic
renamed or deactivated is never brought back (values are never deleted, inv#19).
"""

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.masters.catalogue import MASTERS


def _code_required(model: Any) -> bool:
    column = model.__table__.c.get("code")
    return column is not None and not column.nullable


def ensure_system_values(db: Session, organisation_id: int) -> int:
    """Create or lock the organisation's missing system values and give its starting values; returns how
    many changed."""
    changed = 0
    for mdef in MASTERS.values():
        model = mdef.model
        needs_code = _code_required(model)
        for system_code, name in mdef.system_values:
            of_org = model.organisation_id == organisation_id
            row = db.scalar(select(model).where(of_org, model.system_code == system_code))
            if row is None:
                typed = None
                if needs_code:
                    typed = db.scalar(
                        select(model).where(
                            of_org, func.lower(model.code) == system_code.lower(), model.system_code.is_(None)
                        )
                    )
                if typed is None:
                    typed = db.scalar(
                        select(model).where(
                            of_org, func.lower(model.name) == name.lower(), model.system_code.is_(None)
                        )
                    )
                if typed is not None:
                    typed.system_code = system_code
                    typed.is_active = True
                    row = typed
                else:
                    values: dict[str, Any] = {"code": system_code} if needs_code else {}
                    row = model(
                        organisation_id=organisation_id,
                        name=name,
                        system_code=system_code,
                        is_active=True,
                        **values,
                    )
                    db.add(row)
                changed += 1
                db.flush()
            if mdef.on_activate is not None and row.is_active:
                mdef.on_activate(db, row)
        if (
            mdef.starting_values
            and db.scalar(select(model.id).where(model.organisation_id == organisation_id).limit(1)) is None
        ):
            for order, name in enumerate(mdef.starting_values, start=1):
                db.add(model(organisation_id=organisation_id, name=name, sort_order=order, is_active=True))
                changed += 1
            db.flush()
    return changed
