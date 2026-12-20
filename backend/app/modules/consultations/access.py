"""Who writes, reopens and reads a consultation, and the write lock (F-09-T1; PRD #78 req. 13, 14; tech spec
#78 §Architecture, who writes and who reads, Integrity; Open architecture decision 1).

- The **own rule**: a consultation is written and submitted only by its author, the user whose linked
  doctor (``journeys.access.own_doctor_id``, the one authority) is the consultation's doctor, while it
  is a draft or reopened; a holder of ``consultations.amend_all`` also edits a reopened one. A user with
  no linked doctor writes none.
- Reopen: the author with ``consultations.amend``, or a holder of ``consultations.amend_all``.
- **Read all**: a reader sees every consultation of their organisation and branches (inv#2) submitted at
  least once; a draft never submitted is seen only by its author (404 for anyone else).
- ``last_submitted``: what a reader who is not an editor sees, the latest submitted version (F-09-T5), so a
  reopened consultation shows its last submitted state until it is submitted again.
- ``locked_for_write``: the lock order is the patient row (``patients.lock_patients``) and then the
  consultation row (``FOR UPDATE``, or ``FOR SHARE`` for a notes save), both read afresh; no path takes
  the consultation row first and then waits for the patient row.
"""

from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, Forbidden, NotFound
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.modules.consultations import rules
from app.modules.consultations.models import Consultation, ConsultationVersion
from app.modules.journeys.access import own_doctor_id
from app.modules.patients import service as patients

__all__ = [
    "AMEND",
    "AMEND_ALL",
    "VIEW",
    "WRITE",
    "ensure_editable",
    "last_submitted",
    "locked_for_write",
    "may_edit",
    "may_reopen",
    "own_doctor_id",
    "visible",
]

VIEW = "consultations.view"
WRITE = "consultations.write"
AMEND = "consultations.amend"
AMEND_ALL = "consultations.amend_all"
NOT_YOURS = "Only the consultation's doctor can change it."


def _author(row: Consultation, own_doctor: int | None) -> bool:
    return own_doctor is not None and row.doctor_id == own_doctor


def may_edit(actor: Actor, row: Consultation, own_doctor: int | None) -> bool:
    """The author while the consultation is a draft or reopened; a holder of ``amend_all`` while reopened."""
    if row.status == rules.REOPENED and actor.can(AMEND_ALL):
        return True
    return row.status in rules.EDITABLE and actor.can(WRITE) and _author(row, own_doctor)


def may_reopen(actor: Actor, row: Consultation, own_doctor: int | None) -> bool:
    """The author with ``consultations.amend``, or a holder of ``consultations.amend_all``."""
    return actor.can(AMEND_ALL) or (actor.can(AMEND) and _author(row, own_doctor))


def ensure_editable(db: Session, actor: Actor, row: Consultation) -> None:
    """403 ``not_your_patient`` for anyone but an editor; 409 ``consultation_locked`` once submitted."""
    own = own_doctor_id(db, actor)
    if may_edit(actor, row, own):
        return
    if row.status == rules.SUBMITTED and (_author(row, own) or actor.can(AMEND_ALL)):
        raise Conflict(
            "This consultation is submitted and locked. Reopen it with a reason to change it.",
            code="consultation_locked",
        )
    raise Forbidden(NOT_YOURS, code="not_your_patient")


def visible(db: Session, actor: Actor) -> Select[Consultation]:
    """The active consultations the actor may read: their organisation and branches, submitted at least
    once, or their own drafts."""
    query = scoped(select(Consultation), Consultation, actor).where(Consultation.is_active.is_(True))
    own = own_doctor_id(db, actor)
    seen = Consultation.submitted_version >= 1
    return query.where(or_(seen, Consultation.doctor_id == own) if own is not None else seen)


def last_submitted(db: Session, row: Consultation, number: int | None = None) -> ConsultationVersion | None:
    """The consultation's version ``number`` (by default the latest submitted one), or None."""
    wanted = row.submitted_version if number is None else number
    if wanted < 1 or wanted > row.submitted_version:
        return None
    return db.scalar(
        select(ConsultationVersion).where(
            ConsultationVersion.consultation_id == row.id,
            ConsultationVersion.number == wanted,
            ConsultationVersion.organisation_id == row.organisation_id,
        )
    )


def locked_for_write(
    db: Session, actor: Actor, consultation_id: int, *, shared: bool = False
) -> Consultation:
    """A consultation the actor may read, with its patient row locked first and then its own row
    (``FOR UPDATE``, or ``FOR SHARE`` with ``shared``), both read afresh; 404 otherwise. The patient's
    open state is the caller's check (a closed patient's consultation stays readable)."""
    found = db.scalar(visible(db, actor).where(Consultation.id == consultation_id))
    if found is None:
        raise NotFound("Record not found.")
    if not patients.lock_patients(db, actor, {found.patient_id}):
        raise NotFound("Record not found.")
    row = db.scalar(
        visible(db, actor)
        .where(Consultation.id == consultation_id)
        .with_for_update(of=Consultation, read=shared)
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise NotFound("Record not found.")
    return row
