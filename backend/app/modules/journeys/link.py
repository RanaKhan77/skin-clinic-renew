"""The journey link of an appointment: the AC-APT-03 rule (F-10-T2; task #64; PRD #62 req. 11, 12, 15,
16, 18, 23; REQ-APT-007; VR-020; tech spec #62 §Architecture "The AC-APT-03 rule in F-08").

``check_link`` is the one authority, called by F-08's ``book`` (an existing or a new patient, book and
arrive, rebook) and ``reschedule`` in their own transaction. Imports only the journey models,
``journeys.access``, masters and ``core``, never ``appointments.service``, so the two modules do not
import each other.

- Switch off at the appointment's branch (``journeys.enabled``): a new ``journey_id`` answers 409
  ``journeys_disabled``; otherwise no rule applies and F-08 books as before. A linked appointment
  keeps its link untouched.
- A type with ``needs_journey`` requires a journey (422 ``journey_required``); an optional type takes
  one or none, with the same checks when one is given.
- A given journey is read through ``access.journeys`` (organisation, branches held, own doctor without
  ``journeys.view_all``) and locked ``FOR SHARE``, read afresh: one the actor may not see answers 422
  ``invalid_value``, so ids cannot be probed. Then 422 ``journey_other_patient``, 422
  ``journey_other_branch`` and 409 ``journey_not_active`` (with ``details.status``).
- Reschedule of a linked appointment: the link stays; another journey answers 422
  ``journey_change_not_allowed``; when its type needs a journey, the journey must still be Active.

Lock order: appointment → patient → **journey (shared)** → doctor-day → holiday → leave. A close takes
the journey ``FOR UPDATE``, so a booking and a close racing give a booking against an Active journey
(the close waits) or ``journey_not_active`` (the booking waits and reads the closed row).
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, NotFound
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.modules.journeys import access, rules
from app.modules.journeys.models import TreatmentJourney
from app.modules.masters.models.lists import AppointmentType

FIELD = "journey_id"
REQUIRED = "Choose the patient's treatment journey for this appointment type."
NOT_LISTED = "Choose a journey from the list."
OTHER_PATIENT = "This journey belongs to another patient."
OTHER_BRANCH = "This journey is kept at another branch."
NO_CHANGE = "An appointment stays with its journey; it cannot move to another one."


def _invalid(message: str, code: str) -> AppError:
    return AppError(message, code=code, status_code=422, field=FIELD)


def _not_active(row: TreatmentJourney) -> Conflict:
    label = rules.STATUS_LABELS.get(row.status, row.status)
    return Conflict(
        f"This journey is {label.lower()}; only an Active journey takes appointments.",
        code="journey_not_active",
        field=FIELD,
        details={"status": row.status},
    )


def _needs_journey(db: Session, actor: Actor, type_id: int) -> bool:
    return bool(
        db.scalar(
            select(AppointmentType.needs_journey).where(
                AppointmentType.id == type_id, AppointmentType.organisation_id == actor.organisation_id
            )
        )
    )


def check_link(
    db: Session,
    actor: Actor,
    *,
    patient_id: int | None,
    branch_id: int,
    type_id: int,
    journey_id: int | None,
    current_journey_id: int | None = None,
) -> int | None:
    """Check the journey of an appointment being booked or moved and return the journey id to store
    (``None`` for none). ``patient_id`` is ``None`` for a new patient booked in the same request;
    ``current_journey_id`` is the link an appointment being rescheduled already has."""
    if not access.enabled(db, actor.organisation_id, branch_id):
        if journey_id is not None and journey_id != current_journey_id:
            raise Conflict(access.DISABLED, code="journeys_disabled", field=FIELD)
        return current_journey_id
    needs = _needs_journey(db, actor, type_id)
    if current_journey_id is not None:
        if journey_id is not None and journey_id != current_journey_id:
            raise _invalid(NO_CHANGE, "journey_change_not_allowed")
        if needs:
            # The link exists already: read it within the organisation and branches (the appointment
            # itself was visible), not narrowed by doctor.
            linked = db.scalar(
                scoped(select(TreatmentJourney), TreatmentJourney, actor)
                .where(TreatmentJourney.id == current_journey_id)
                .with_for_update(of=TreatmentJourney, read=True)
                .execution_options(populate_existing=True)
            )
            if linked is None:
                raise NotFound("Record not found.")
            if linked.status != rules.ACTIVE:
                raise _not_active(linked)
        return current_journey_id
    if journey_id is None:
        if needs:
            raise _invalid(REQUIRED, "journey_required")
        return None
    row = db.scalar(
        access.journeys(db, actor)
        .where(TreatmentJourney.id == journey_id, TreatmentJourney.is_active.is_(True))
        .with_for_update(of=TreatmentJourney, read=True)
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise _invalid(NOT_LISTED, "invalid_value")
    if row.patient_id != patient_id:
        raise _invalid(OTHER_PATIENT, "journey_other_patient")
    if row.branch_id != branch_id:
        raise _invalid(OTHER_BRANCH, "journey_other_branch")
    if row.status != rules.ACTIVE:
        raise _not_active(row)
    return row.id
