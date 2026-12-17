"""Branches, outside locations and departments (F-02-T01; REQ-ACC-001, REQ-LOC-007; PRD req. 1-3, 15).

- Every read goes through ``scoped`` / ``ensure_visible``: another organisation's ids, and for a
  user without "all branches" another branch's ids, answer 404 (inv#2).
- Branches and departments are deactivated (``is_active``), never deleted (inv#5).
- Edits carry the ``version`` the screen loaded (inv#11); audit rows are written by the session
  hook (inv#6).
- ``outside_location`` is accepted only while the setting ``locations.outside_enabled`` is on.
- A branch's state is a state master of the organisation (F-04-T2).
- Licence details and the over-limit status, organisation branding and branch overrides
  (F-02-T04): only the actor's own organisation is read or changed.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, NotFound
from app.core.request_context import Actor
from app.core.scoping import ensure_visible, scoped
from app.core.versioning import check_version
from app.modules.access.models import AppUser
from app.modules.files.models import StoredFile
from app.modules.masters.billing import ensure_bill_series_for_branch
from app.modules.masters.models.pharmacy import State
from app.modules.org.models import BRANCH_KINDS, Branch, Department, Organisation
from app.modules.org.schemas import (
    BranchCreate,
    BranchUpdate,
    BrandingIn,
    DepartmentCreate,
    DepartmentUpdate,
    LicenceIn,
    LicenceStatusOut,
)
from app.modules.settings.service import get_setting

OUTSIDE_LOCATION = "outside_location"
LOGO_CATEGORY = "logo"


def outside_enabled(db: Session, actor: Actor) -> bool:
    return bool(get_setting("locations.outside_enabled", organisation_id=actor.organisation_id, db=db))


def allowed_kinds(db: Session, actor: Actor) -> list[str]:
    enabled = outside_enabled(db, actor)
    return [kind for kind in BRANCH_KINDS if kind != OUTSIDE_LOCATION or enabled]


def _check_kind(db: Session, actor: Actor, kind: str, current: str | None = None) -> None:
    if kind != current and kind not in allowed_kinds(db, actor):
        raise AppError(
            "Outside locations are switched off in settings.",
            code="outside_locations_disabled",
            status_code=422,
            field="kind",
        )


def _check_state(db: Session, actor: Actor, state_id: int | None, current: int | None = None) -> None:
    """The branch's state must be a state of the organisation (another organisation's is answered
    like a missing one, inv#2); a new choice must be active, while a branch keeps the state it has
    (F-04-T2)."""
    if state_id is None:
        return
    state = db.get(State, state_id)
    if state is None or state.organisation_id != actor.organisation_id:
        raise AppError(
            "This state was not found.", code="unknown_reference", status_code=422, field="state_id"
        )
    if state_id != current and not state.is_active:
        raise AppError(
            "This state is no longer offered. Choose another one.",
            code="inactive_reference",
            status_code=422,
            field="state_id",
        )


def _duplicate_code() -> Conflict:
    return Conflict("This code is already in use.", code="duplicate_code", field="code")


def _apply(record: Any, changes: dict[str, Any]) -> None:
    for name, value in changes.items():
        setattr(record, name, value)


# --- Branches -----------------------------------------------------------------------------------


def _branch_query(actor: Actor) -> Select[Branch]:
    query = scoped(select(Branch), Branch, actor)
    if not actor.all_branches:
        query = query.where(Branch.id.in_(actor.branch_ids))
    return query


def list_branches(db: Session, actor: Actor) -> Sequence[Branch]:
    return db.scalars(_branch_query(actor).order_by(Branch.code)).all()


def get_branch(db: Session, actor: Actor, branch_id: int) -> Branch:
    branch = db.scalar(_branch_query(actor).where(Branch.id == branch_id))
    if branch is None or not actor.can_see_branch(branch.id):
        raise NotFound("Record not found.")
    ensure_visible(branch, actor)
    return branch


def _branch_code_taken(db: Session, actor: Actor, code: str, exclude_id: int | None = None) -> bool:
    query = select(Branch.id).where(
        Branch.organisation_id == actor.organisation_id, func.lower(Branch.code) == code.lower()
    )
    if exclude_id is not None:
        query = query.where(Branch.id != exclude_id)
    return db.scalar(query) is not None


def create_branch(db: Session, actor: Actor, data: BranchCreate) -> Branch:
    _check_kind(db, actor, data.kind)
    _check_state(db, actor, data.state_id)
    if _branch_code_taken(db, actor, data.code):
        raise _duplicate_code()
    branch = Branch(organisation_id=actor.organisation_id, is_active=True, **data.model_dump())
    db.add(branch)
    db.flush()
    # Every active bill category's series on the new branch (F-04, tech spec #25 decision 5).
    ensure_bill_series_for_branch(db, branch.organisation_id, branch.id)
    db.refresh(branch)
    return branch


def update_branch(db: Session, actor: Actor, branch_id: int, data: BranchUpdate) -> Branch:
    branch = get_branch(db, actor, branch_id)
    check_version(branch, data.version)
    changes = data.model_dump(exclude_unset=True, exclude={"version"})
    if "kind" in changes:
        _check_kind(db, actor, changes["kind"], current=branch.kind)
    if "state_id" in changes:
        _check_state(db, actor, changes["state_id"], current=branch.state_id)
    if "code" in changes and _branch_code_taken(db, actor, changes["code"], exclude_id=branch.id):
        raise _duplicate_code()
    reactivated = changes.get("is_active") is True and not branch.is_active
    _apply(branch, changes)
    db.flush()
    if reactivated:
        # Bill categories added while it was inactive get their series too (F-04, decision 5).
        ensure_bill_series_for_branch(db, branch.organisation_id, branch.id)
    return branch


# --- Departments --------------------------------------------------------------------------------


def list_departments(db: Session, actor: Actor, branch_id: int) -> Sequence[Department]:
    branch = get_branch(db, actor, branch_id)
    query = scoped(select(Department), Department, actor, branch_id=branch.id)
    return db.scalars(query.order_by(Department.code)).all()


def get_department(db: Session, actor: Actor, department_id: int) -> Department:
    query = scoped(select(Department).where(Department.id == department_id), Department, actor)
    department = db.scalar(query)
    if department is None:
        raise NotFound("Record not found.")
    ensure_visible(department, actor)
    return department


def _department_code_taken(db: Session, branch_id: int, code: str, exclude_id: int | None = None) -> bool:
    query = select(Department.id).where(
        Department.branch_id == branch_id, func.lower(Department.code) == code.lower()
    )
    if exclude_id is not None:
        query = query.where(Department.id != exclude_id)
    return db.scalar(query) is not None


def create_department(db: Session, actor: Actor, branch_id: int, data: DepartmentCreate) -> Department:
    branch = get_branch(db, actor, branch_id)
    if _department_code_taken(db, branch.id, data.code):
        raise _duplicate_code()
    department = Department(
        organisation_id=branch.organisation_id, branch_id=branch.id, is_active=True, **data.model_dump()
    )
    db.add(department)
    db.flush()
    db.refresh(department)
    return department


def update_department(db: Session, actor: Actor, department_id: int, data: DepartmentUpdate) -> Department:
    department = get_department(db, actor, department_id)
    check_version(department, data.version)
    changes = data.model_dump(exclude_unset=True, exclude={"version"})
    if "code" in changes and _department_code_taken(
        db, department.branch_id, changes["code"], exclude_id=department.id
    ):
        raise _duplicate_code()
    _apply(department, changes)
    db.flush()
    return department


# --- Licence (F-02-T04; REQ-ACC-009, D-01) --------------------------------------------------------


def _organisation(db: Session, actor: Actor) -> Organisation:
    """The actor's own organisation: the only one these endpoints read or change (inv#2)."""
    organisation = db.get(Organisation, actor.organisation_id)
    if organisation is None:
        raise NotFound("Record not found.")
    return organisation


def _save_whole(record: Any, data: LicenceIn | BrandingIn) -> None:
    check_version(record, data.version)
    _apply(record, data.model_dump(exclude={"version"}))


def get_licence(db: Session, actor: Actor) -> Organisation:
    return _organisation(db, actor)


def save_licence(db: Session, actor: Actor, data: LicenceIn) -> Organisation:
    organisation = _organisation(db, actor)
    _save_whole(organisation, data)
    db.flush()
    return organisation


def _over(count: int, allowed: int | None, warn: bool) -> bool:
    return warn and allowed is not None and count > allowed


def licence_status(db: Session, actor: Actor) -> LicenceStatusOut:
    """Counts of the whole organisation: active, unblocked, non-system users and active branches
    of both kinds. A warning only; nothing is refused because of the licence."""
    organisation = _organisation(db, actor)
    users = db.scalar(
        select(func.count(AppUser.id)).where(
            AppUser.organisation_id == organisation.id,
            AppUser.is_active.is_(True),
            AppUser.is_blocked.is_(False),
            AppUser.is_system.is_(False),
        )
    )
    branches = db.scalar(
        select(func.count(Branch.id)).where(
            Branch.organisation_id == organisation.id, Branch.is_active.is_(True)
        )
    )
    warn = bool(get_setting("licence.warn_over_limit", organisation_id=organisation.id, db=db))
    return LicenceStatusOut(
        licence_holder=organisation.licence_holder,
        support_ends_on=organisation.support_ends_on,
        users_active=users or 0,
        users_allowed=organisation.licence_users_allowed,
        branches_active=branches or 0,
        branches_allowed=organisation.licence_branches_allowed,
        over_users=_over(users or 0, organisation.licence_users_allowed, warn),
        over_branches=_over(branches or 0, organisation.licence_branches_allowed, warn),
        warn_enabled=warn,
    )


# --- Branding (F-02-T04; REQ-ACC-008) --------------------------------------------------------------


def _check_logo(db: Session, actor: Actor, file_id: int | None) -> None:
    """A logo is an active stored file of the actor's organisation (404 otherwise) in the logo
    category, so branding can never expose another kind of file to every user."""
    if file_id is None:
        return
    stored = ensure_visible(db.get(StoredFile, file_id), actor)
    if not stored.is_active:
        raise NotFound("Record not found.")
    if stored.category != LOGO_CATEGORY:
        raise AppError(
            "Choose a file uploaded as a logo.", code="invalid_logo", status_code=422, field="logo_file_id"
        )


def get_organisation_branding(db: Session, actor: Actor) -> Organisation:
    return _organisation(db, actor)


def save_organisation_branding(db: Session, actor: Actor, data: BrandingIn) -> Organisation:
    organisation = _organisation(db, actor)
    _check_logo(db, actor, data.logo_file_id)
    _save_whole(organisation, data)
    db.flush()
    return organisation


def get_branch_branding(db: Session, actor: Actor, branch_id: int) -> Branch:
    return get_branch(db, actor, branch_id)


def save_branch_branding(db: Session, actor: Actor, branch_id: int, data: BrandingIn) -> Branch:
    branch = get_branch(db, actor, branch_id)
    _check_logo(db, actor, data.logo_file_id)
    _save_whole(branch, data)
    db.flush()
    return branch


@dataclass(frozen=True)
class ResolvedBranding:
    display_name: str
    logo_file_id: int | None
    accent_colour: str | None
    bill_header_lines: str | None


def resolve_branding(db: Session, organisation_id: int, branch_id: int | None) -> ResolvedBranding:
    """Each field from the branch when it sets one, else from the organisation; the name falls
    back to the organisation's name so the shell always has one."""
    organisation = db.get(Organisation, organisation_id)
    if organisation is None:
        raise NotFound("Record not found.")
    branch = None
    if branch_id is not None:
        branch = db.scalar(
            select(Branch).where(Branch.id == branch_id, Branch.organisation_id == organisation_id)
        )

    def pick(field: str) -> Any:
        value = getattr(branch, field, None) if branch is not None else None
        return value if value is not None else getattr(organisation, field)

    return ResolvedBranding(
        display_name=pick("display_name") or organisation.name,
        logo_file_id=pick("logo_file_id"),
        accent_colour=pick("accent_colour"),
        bill_header_lines=pick("bill_header_lines"),
    )
