"""The two central checks of journeys (F-10-T1; PRD #62 req. 15, 23; tech spec #62 §Architecture, feature
access and visibility). Imports only the journey models, settings and ``core``, so F-08's booking and
arrival can import it without a loop.

- ``enabled`` / ``ensure_writable``: the ``journeys.enabled`` switch, an organisation value with a
  per-branch override. When it is off at a branch, that branch's journeys are read-only: every journey
  write answers 409 ``journeys_disabled``; no read calls it and nothing is deleted or hidden. (The
  attended session written by an F-08 arrival is the one exception and does not call it.)
- ``visible_doctor_ids`` / ``visible``: a user with ``journeys.view_all`` sees and acts on every
  journey at their branches; a user without it only on the journeys whose doctor is the doctor linked
  to their account, and none when no doctor is linked. Another doctor's journey answers 404, as
  another branch's does.
"""

from sqlalchemy import Select, false, select
from sqlalchemy.orm import Session

from app.core.errors import Conflict
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.modules.access.models import AppUser
from app.modules.journeys.models import TreatmentJourney
from app.modules.settings.service import get_setting

ENABLED_SETTING = "journeys.enabled"
VIEW_ALL = "journeys.view_all"
DISABLED = "Treatment journeys are switched off at this branch; journeys are read-only."


def enabled(db: Session, organisation_id: int, branch_id: int | None) -> bool:
    return bool(get_setting(ENABLED_SETTING, organisation_id=organisation_id, branch_id=branch_id, db=db))


def ensure_writable(db: Session, actor: Actor, branch_id: int | None, *, field: str | None = None) -> None:
    """Refuse a journey write at ``branch_id`` while the switch is off there (409 ``journeys_disabled``)."""
    if not enabled(db, actor.organisation_id, branch_id):
        raise Conflict(DISABLED, code="journeys_disabled", field=field)


def own_doctor_id(db: Session, actor: Actor) -> int | None:
    """The doctor linked to the actor's user account, if any."""
    if actor.user_id is None:
        return None
    return db.scalar(select(AppUser.doctor_id).where(AppUser.id == actor.user_id))


def visible_doctor_ids(db: Session, actor: Actor) -> set[int] | None:
    """None (no limit) with ``journeys.view_all``; else the actor's own doctor, or no doctor."""
    if actor.can(VIEW_ALL):
        return None
    doctor_id = own_doctor_id(db, actor)
    return {doctor_id} if doctor_id is not None else set()


def visible[*Ts](stmt: Select[*Ts], db: Session, actor: Actor) -> Select[*Ts]:
    """Narrow a query of ``treatment_journey`` to the journeys the actor may see by doctor."""
    doctors = visible_doctor_ids(db, actor)
    if doctors is None:
        return stmt
    return stmt.where(TreatmentJourney.doctor_id.in_(doctors) if doctors else false())


def journeys(db: Session, actor: Actor, *, branch_id: int | None = None) -> Select[TreatmentJourney]:
    """The journeys the actor may see: their organisation and branches (inv#2), by doctor."""
    return visible(scoped(select(TreatmentJourney), TreatmentJourney, actor, branch_id=branch_id), db, actor)
