"""Doctor branches, weekly timings and the user link (F-04-T3; Master PRD F-04-T01; PRD #25 req. 2 and
11; tech spec #25 §Architecture req. 2).

- Branches (inv#2): an actor sets a doctor's branches only within the branches they hold; links to
  branches they cannot see are kept untouched and are not shown to them. A removed link is
  deactivated, never deleted, and comes back when the branch is chosen again.
- Weekly timings are replaced per branch. The branch must be one the actor sees (404 otherwise) and,
  to save timings, one the doctor works at. Per row: start before end, a break (both ends or none)
  inside the timing, valid to on or after valid from. Rows of the same weekday may not overlap in
  time while their validity periods overlap (422 ``schedule_overlap``). Slots, holidays, leave and
  booking are F-08's.
- The user link is kept on the user (``app_user.doctor_id``): one user per doctor and one doctor per
  user; the user must be one the actor may see (F-02's rule), so another organisation's user is
  answered like a missing one. While the link is held by a user the actor cannot see, they may not
  relink or clear it (409 ``user_link_hidden``): nothing of a user outside their reach changes.

Every write sends the doctor's ``version`` and moves it (inv#11), so a form holding the old one is
outdated. Writes need the doctor master's write rule, reads its read rule (403 otherwise). Every
write is audited by the session hook (inv#6).
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, NotFound
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.core.versioning import check_version
from app.modules.access import service as access_service
from app.modules.access.models import AppUser
from app.modules.masters import service
from app.modules.masters.framework import output
from app.modules.masters.models.doctors import DoctorBranch, DoctorSchedule
from app.modules.org.models import Branch

KEY = "doctors"
WEEKDAYS = range(7)  # 0 Monday to 6 Sunday
# Minutes in a day: the natural bound of a slot.
MAX_SLOT_MINUTES = 24 * 60


@dataclass(frozen=True)
class TimingRow:
    weekday: int
    start_time: time
    end_time: time
    slot_minutes: int | None = None
    break_start: time | None = None
    break_end: time | None = None
    valid_from: date | None = None
    valid_to: date | None = None


def _invalid(message: str, code: str, field: str | None) -> AppError:
    return AppError(message, code=code, status_code=422, field=field)


def _doctor(db: Session, actor: Actor, doctor_id: int, *, write: bool) -> Any:
    return service.fetch_for(db, actor, KEY, doctor_id, write=write)


def _moved(doctor: Any) -> None:
    """Move the doctor's version: a form holding the old one is now outdated."""
    doctor.updated_at = datetime.now(UTC)


def _visible_branch(db: Session, actor: Actor, branch_id: int, field: str) -> Branch:
    """A branch of the actor's organisation that they hold; anything else answers like a missing one."""
    branch = db.get(Branch, branch_id)
    if (
        branch is None
        or branch.organisation_id != actor.organisation_id
        or not actor.can_see_branch(branch.id)
    ):
        raise NotFound("This branch was not found.", code="unknown_reference", field=field)
    return branch


# --- Branches -------------------------------------------------------------------------------------


def _links(db: Session, actor: Actor, doctor_id: int) -> dict[int, DoctorBranch]:
    """The doctor's branch links (active or not) at the branches the actor sees."""
    query = scoped(select(DoctorBranch), DoctorBranch, actor).where(DoctorBranch.doctor_id == doctor_id)
    return {link.branch_id: link for link in db.scalars(query)}


def _branches_out(db: Session, actor: Actor, doctor: Any) -> dict[str, Any]:
    links = _links(db, actor, doctor.id)
    return {"version": doctor.version, "branch_ids": sorted(b for b, link in links.items() if link.is_active)}


def get_branches(db: Session, actor: Actor, doctor_id: int) -> dict[str, Any]:
    return _branches_out(db, actor, _doctor(db, actor, doctor_id, write=False))


def replace_branches(
    db: Session, actor: Actor, doctor_id: int, branch_ids: list[int], *, version: int | None
) -> dict[str, Any]:
    doctor = _doctor(db, actor, doctor_id, write=True)
    check_version(doctor, version)
    wanted = list(dict.fromkeys(branch_ids))
    links = _links(db, actor, doctor.id)
    for branch_id in wanted:
        branch = _visible_branch(db, actor, branch_id, "branch_ids")
        held = branch_id in links and links[branch_id].is_active
        if not branch.is_active and not held:
            raise _invalid("An inactive branch cannot be chosen.", "branch_inactive", "branch_ids")
    for branch_id, link in links.items():
        if link.is_active and branch_id not in wanted:
            # The doctor no longer works at this branch: the weekly timings there go with the link,
            # in the same transaction (each row audited by the session hook).
            for row in _timings(db, actor, doctor.id, branch_id):
                row.is_active = False
        link.is_active = branch_id in wanted
    for branch_id in wanted:
        if branch_id not in links:
            db.add(
                DoctorBranch(
                    organisation_id=actor.organisation_id,
                    branch_id=branch_id,
                    doctor_id=doctor.id,
                    is_active=True,
                )
            )
    _moved(doctor)
    db.flush()
    return _branches_out(db, actor, doctor)


# --- Weekly timings -------------------------------------------------------------------------------


def _timing_out(row: DoctorSchedule) -> dict[str, Any]:
    return {
        "id": row.id,
        "weekday": row.weekday,
        "start_time": output(row.start_time),
        "end_time": output(row.end_time),
        "slot_minutes": row.slot_minutes,
        "break_start": output(row.break_start),
        "break_end": output(row.break_end),
        "valid_from": output(row.valid_from),
        "valid_to": output(row.valid_to),
    }


def _timings(db: Session, actor: Actor, doctor_id: int, branch_id: int) -> list[DoctorSchedule]:
    query = scoped(select(DoctorSchedule), DoctorSchedule, actor, branch_id=branch_id).where(
        DoctorSchedule.doctor_id == doctor_id, DoctorSchedule.is_active.is_(True)
    )
    return list(
        db.scalars(query.order_by(DoctorSchedule.weekday, DoctorSchedule.start_time, DoctorSchedule.id))
    )


def _schedule_out(db: Session, actor: Actor, doctor: Any, branch_id: int) -> dict[str, Any]:
    return {
        "version": doctor.version,
        "branch_id": branch_id,
        "rows": [_timing_out(r) for r in _timings(db, actor, doctor.id, branch_id)],
    }


def get_schedule(db: Session, actor: Actor, doctor_id: int, branch_id: int) -> dict[str, Any]:
    doctor = _doctor(db, actor, doctor_id, write=False)
    _visible_branch(db, actor, branch_id, "branch_id")
    return _schedule_out(db, actor, doctor, branch_id)


def _check_row(index: int, row: TimingRow) -> None:
    field = f"rows[{index}]"
    if row.weekday not in WEEKDAYS:
        raise _invalid("Choose a weekday from Monday (0) to Sunday (6).", "invalid_value", field)
    if row.slot_minutes is not None and not 1 <= row.slot_minutes <= MAX_SLOT_MINUTES:
        raise _invalid(f"Enter a slot of 1 to {MAX_SLOT_MINUTES} minutes.", "invalid_value", field)
    if row.start_time >= row.end_time:
        raise _invalid("The start must be before the end.", "invalid_times", field)
    if (row.break_start is None) != (row.break_end is None) or (
        row.break_start is not None
        and row.break_end is not None
        and not (row.start_time <= row.break_start < row.break_end <= row.end_time)
    ):
        raise _invalid("The break must have a start and an end inside the timing.", "break_outside", field)
    if row.valid_from is not None and row.valid_to is not None and row.valid_to < row.valid_from:
        raise _invalid("Valid to must be on or after valid from.", "invalid_dates", field)


def _periods_meet(a: TimingRow, b: TimingRow) -> bool:
    starts_before_b_ends = a.valid_from is None or b.valid_to is None or a.valid_from <= b.valid_to
    b_starts_before_a_ends = b.valid_from is None or a.valid_to is None or b.valid_from <= a.valid_to
    return starts_before_b_ends and b_starts_before_a_ends


def _overlap(rows: list[TimingRow]) -> int | None:
    """The index of the first row that overlaps an earlier one, or None."""
    for j, b in enumerate(rows):
        for a in rows[:j]:
            if (
                a.weekday == b.weekday
                and a.start_time < b.end_time
                and b.start_time < a.end_time
                and _periods_meet(a, b)
            ):
                return j
    return None


def replace_schedule(
    db: Session, actor: Actor, doctor_id: int, branch_id: int, rows: list[TimingRow], *, version: int | None
) -> dict[str, Any]:
    doctor = _doctor(db, actor, doctor_id, write=True)
    _visible_branch(db, actor, branch_id, "branch_id")
    check_version(doctor, version)
    link = _links(db, actor, doctor.id).get(branch_id)
    if link is None or not link.is_active:
        raise _invalid(
            "The doctor does not work at this branch: add the branch first.", "branch_not_linked", "branch_id"
        )
    for index, row in enumerate(rows):
        _check_row(index, row)
    clash = _overlap(rows)
    if clash is not None:
        raise _invalid(
            "This timing overlaps another one on the same day.", "schedule_overlap", f"rows[{clash}]"
        )
    for old in _timings(db, actor, doctor.id, branch_id):
        old.is_active = False
    for row in rows:
        db.add(
            DoctorSchedule(
                organisation_id=actor.organisation_id,
                branch_id=branch_id,
                doctor_id=doctor.id,
                is_active=True,
                **row.__dict__,
            )
        )
    _moved(doctor)
    db.flush()
    return _schedule_out(db, actor, doctor, branch_id)


_TIMING_FIELDS = tuple(TimingRow.__dataclass_fields__)


def import_timing(db: Session, actor: Actor, doctor: Any, branch_id: int, row: TimingRow) -> str:
    """One weekly timing from an Excel import (F-04-T4), matched on doctor, branch, weekday and start
    time: updates the matching row or adds one, with the checks of ``replace_schedule`` (the doctor
    works at the branch, a valid row, no overlap with the branch's other timings). A new timing for
    an inactive doctor is refused. Returns ``add``, ``update`` or ``unchanged``; the caller checks the
    doctor master's write rule and that the branch is one the actor sees."""
    link = _links(db, actor, doctor.id).get(branch_id)
    if link is None or not link.is_active:
        raise _invalid(
            "The doctor does not work at this branch: add the branch first.", "branch_not_linked", "branch"
        )
    _check_row(0, row)
    existing = _timings(db, actor, doctor.id, branch_id)
    matched = next((t for t in existing if t.weekday == row.weekday and t.start_time == row.start_time), None)
    if matched is None and not doctor.is_active:
        raise _invalid(
            "This doctor is no longer active: a new timing cannot be added.", "inactive_reference", "doctor"
        )
    others = [
        TimingRow(**{name: getattr(t, name) for name in _TIMING_FIELDS}) for t in existing if t is not matched
    ]
    if _overlap([*others, row]) is not None:
        raise _invalid("This timing overlaps another one on the same day.", "schedule_overlap", None)
    if matched is not None:
        changes = {n: v for n, v in row.__dict__.items() if getattr(matched, n) != v}
        if not changes:
            return "unchanged"
        for name, value in changes.items():
            setattr(matched, name, value)
        action = "update"
    else:
        db.add(
            DoctorSchedule(
                organisation_id=actor.organisation_id,
                branch_id=branch_id,
                doctor_id=doctor.id,
                is_active=True,
                **row.__dict__,
            )
        )
        action = "add"
    _moved(doctor)
    db.flush()
    return action


# --- The user link --------------------------------------------------------------------------------


def _linked_users(db: Session, actor: Actor, doctor_id: int) -> list[AppUser]:
    """Every user of the organisation linked to the doctor, seen by the actor or not: the caller
    decides what of them may be shown or changed (F-02's visibility rule, ``_seen``)."""
    query = scoped(select(AppUser), AppUser, actor).where(AppUser.doctor_id == doctor_id)
    return list(db.scalars(query))


def _seen(db: Session, actor: Actor, user: AppUser) -> bool:
    try:
        access_service.get_user(db, actor, user.id)
    except NotFound:
        return False
    return True


def _user_out(db: Session, actor: Actor, doctor: Any) -> dict[str, Any]:
    users = _linked_users(db, actor, doctor.id)
    seen = [u for u in users if _seen(db, actor, u)]
    return {
        "version": doctor.version,
        "user": None
        if not seen
        else {"id": seen[0].id, "username": seen[0].username, "full_name": seen[0].full_name},
        # A user linked at branches the actor cannot see is not named to them.
        "has_hidden_user": len(seen) < len(users),
    }


def get_user_link(db: Session, actor: Actor, doctor_id: int) -> dict[str, Any]:
    return _user_out(db, actor, _doctor(db, actor, doctor_id, write=False))


def set_user_link(
    db: Session, actor: Actor, doctor_id: int, user_id: int | None, *, version: int | None
) -> dict[str, Any]:
    doctor = _doctor(db, actor, doctor_id, write=True)
    check_version(doctor, version)
    user: AppUser | None = None
    if user_id is not None:
        try:
            user = access_service.get_user(db, actor, user_id)
        except NotFound:
            raise NotFound("This user was not found.", code="unknown_reference", field="user_id") from None
        if not user.is_active:
            raise _invalid("An inactive user cannot be linked.", "user_inactive", "user_id")
        if user.doctor_id is not None and user.doctor_id != doctor.id:
            raise Conflict(
                "This user is already linked to another doctor.", code="user_already_linked", field="user_id"
            )
    linked_users = _linked_users(db, actor, doctor.id)
    if any(not _seen(db, actor, linked) for linked in linked_users):
        raise Conflict(
            "This doctor is linked to a user outside your branches: an administrator of every branch "
            "can change the link.",
            code="user_link_hidden",
            field="user_id",
        )
    for linked in linked_users:
        if user is None or linked.id != user.id:
            linked.doctor_id = None
    db.flush()
    if user is not None:
        user.doctor_id = doctor.id
    _moved(doctor)
    service.flush_unique(
        db, "This user is already linked to another doctor.", "user_already_linked", "user_id"
    )
    return _user_out(db, actor, doctor)
