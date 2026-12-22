"""Permission declarations (REQ-ACC-003, TR-BE-05).

Every route declares exactly one access rule through a dependency:
- ``require("code")``: signed in and holding the permission,
- ``require_any("a", "b")``: signed in and holding at least one of the permissions,
- ``signed_in()``: any signed-in user (own profile, sign-out),
- ``public()``: no sign-in (sign-in itself, health).

While a user must change a temporary password (F-02-T02), ``require(...)`` and ``signed_in()``
refuse with 403 ``password_change_required``; only routes declared with
``signed_in(allow_pending_password=True)`` (own profile, sign-out, change password) answer.

tests/test_permissions_declared.py fails any route without one. The permission list lives here
in code and is synced into the ``permission`` table (``python -m app.cli sync-permissions``).
"""

from collections.abc import Callable
from typing import Any

from fastapi import Depends

from app.core.errors import Forbidden
from app.core.request_context import Actor

# code -> (module, description). Features add their own entries, with their default roles in
# DEFAULT_ROLES and, for a new module, its title in MODULE_TITLES (inv#9).
PERMISSIONS: dict[str, tuple[str, str]] = {
    "audit.view": ("audit", "View the activity history"),
    "files.upload": ("files", "Upload files"),
    "files.view": ("files", "Open files (photos, consent pages, reports)"),
    "files.original": ("files", "Download an original image with its embedded details"),
    "admin.users.view": ("admin", "View users, their roles, branches and departments"),
    "admin.users.manage": ("admin", "Manage users, roles and branches"),
    "admin.settings.view": ("admin", "View settings"),
    "admin.settings.manage": ("admin", "Change settings"),
    # F-03: the Manager may be given the Billing and Reports settings (Master PRD §11).
    "admin.settings.billing": ("admin", "Change the Billing and payments settings"),
    "admin.settings.reports": ("admin", "Change the Reports and data settings"),
    "admin.branches.view": ("admin", "View branches, outside locations and departments"),
    "admin.branches.manage": (
        "admin",
        "Add, edit and deactivate branches, outside locations and departments",
    ),
    "admin.roles.manage": ("admin", "Add, rename and deactivate roles and change their permissions"),
    # F-04: Admin › Masters (Master PRD §3.2 "Masters": Admin full, Manager view, Pharmacist
    # medicines and suppliers).
    "masters.view": ("masters", "View every master"),
    "masters.manage": ("masters", "Add, edit, deactivate and import every master"),
    "masters.pharmacy.manage": (
        "masters",
        "View and maintain the pharmacy masters; view the GST rates and places they use",
    ),
    # F-05: the migration (Master PRD §3.1 lists it under the Organisation admin).
    "migration.view": ("migration", "View migration runs and the master review"),
    "migration.manage": (
        "migration",
        "Change value maps, sign the master review off, and be the operator of a migration run",
    ),
    # F-06: Reception › Register and Patients (Master PRD §3.2 "Registration and patient profile":
    # Admin full, Manager view, Reception full, Doctor view, Procedure staff view, Pharmacist view).
    "patients.view": ("patients", "Search and read patients, their visits, documents and OP slips"),
    "patients.manage": ("patients", "Register and edit patients and open visits"),
    "patients.close_duplicate": ("patients", "Close a duplicate patient into the kept one, and reopen it"),
    # F-08: Reception › Appointments (Master PRD §3.2 "Appointments": Admin full, Manager view,
    # Reception full, Doctor view own, Procedure staff view; tech spec #55 Open architecture decision 3).
    "appointments.view": (
        "appointments",
        "See the diary, arrived today, the missed and needs-attention lists, holidays and leave",
    ),
    "appointments.view_all": (
        "appointments",
        "See every doctor's column (without it: only the doctor linked to the user)",
    ),
    "appointments.manage": (
        "appointments",
        "Book, reschedule, cancel, mark arrived and close a missed appointment",
    ),
    "appointments.overbook": ("appointments", "Add a patient to a taken slot while overbooking is on"),
    "appointments.schedule.manage": (
        "appointments",
        "Add, edit, deactivate and reactivate clinic holidays and doctors' leave",
    ),
    # F-10: treatment journeys (PRD #62 req. 16; Product Owner decisions of 2026-12-19, which differ
    # from Master PRD §3.2 on purpose: the administrator holds every code and doctors and
    # administrators close, discontinue and reopen).
    "journeys.view": (
        "journeys",
        "See journeys, their status and progress, the timeline and the Treatments list",
    ),
    "journeys.view_all": (
        "journeys",
        "See and act on every journey at the user's branches (without it: only journeys whose doctor "
        "is linked to the user)",
    ),
    "journeys.create": ("journeys", "Start a journey"),
    "journeys.edit": (
        "journeys",
        "Edit a journey, put it on hold or resume it, record a completed session without an "
        "appointment, undo a session completion",
    ),
    "journeys.close": ("journeys", "Mark a journey Completed"),
    "journeys.cancel": ("journeys", "Mark a journey Discontinued"),
    "journeys.reopen": ("journeys", "Reopen a Completed or Discontinued journey"),
    "journeys.notes.view": ("journeys", "Read journey notes, outcome notes and reasons"),
    "journeys.notes.create": ("journeys", "Add a note to a journey"),
    "journeys.sessions.view": ("journeys", "See a journey's session records"),
    "journeys.sessions.complete": ("journeys", "Mark an attended session completed"),
    # F-07: initial assessment and the checklist templates (PRD #70 req. 11; tech spec #70 Open
    # architecture decisions 1 and 3, Product Owner 2026-12-19). Differs from Master PRD §3.2 on purpose:
    # the administrator holds every code and reception does not update by default.
    "assessments.view": (
        "assessments",
        'See assessments, their versions and the "Assessment not done" status',
    ),
    "assessments.fill": (
        "assessments",
        "Fill a new assessment, Update (a new one pre-filled) and No change (carry forward)",
    ),
    "assessments.update": ("assessments", "Save a new version of a saved assessment"),
    "checklists.manage": (
        "checklists",
        "Create and rename checklist templates and edit their questions and options",
    ),
    # F-09: doctor consultations (PRD #78 req. 13; tech spec #78 Open architecture decision 1, Product
    # Owner 2026-12-20). Differs from Master PRD §3.2 on purpose: the administrator holds every code, and
    # reception and the pharmacist see no clinical notes (F-12 and F-15 give them their lists).
    "consultations.view": (
        "consultations",
        "Read the consultations of the user's branches (submitted ones; one's own drafts), their versions, "
        "a journey's consultations and the case sheet",
    ),
    "consultations.write": (
        "consultations",
        "See one's own queue; start, edit and submit one's own consultations and their notes; add a "
        "diagnosis keyword inline",
    ),
    "consultations.amend": ("consultations", "Reopen one's own submitted consultation with a reason"),
    "consultations.amend_all": (
        "consultations",
        "Reopen and edit any consultation of the user's branches",
    ),
    # F-11: billing, payments and bill prints (Master PRD §3.2 "Billing and payments": Admin F, Manager A,
    # Reception F; tech spec #95 Open architecture decision 4, Product Owner 2026-12-21).
    "billing.view": (
        "billing",
        "Read bills, payments, refunds, the outstanding list, a patient's bills, the day's figures and "
        "closes",
    ),
    "billing.print": (
        "billing",
        "Print the bill, consolidated bill, receipt, refund note and day close (Save as PDF through the "
        "browser)",
    ),
    "billing.create": ("billing", "Create consultation and procedure bills"),
    "billing.edit": ("billing", "Edit a bill that has no payment, with a reason"),
    "billing.collect": ("billing", "Take payments, allocate them and apply on-account money"),
    "billing.cancel": ("billing", "Cancel a bill with a reason within the cancel window"),
    "billing.refunds.approve": ("billing", "Record a refund against a bill (the approve-refunds right)"),
    "billing.expenses": ("billing", "Record, edit and remove the day's petty expenses"),
    "billing.dayclose": ("billing", "Close the day"),
    "billing.dayclose.reopen": ("billing", "Reopen a closed day with a reason"),
    # F-14: pharmacy purchasing and stock (PRD #86 req. 11; tech spec #86 decision 2, Product Owner
    # 2026-12-20; Master PRD §3.2 "Pharmacy and stock": Admin full, Manager view, Pharmacist full,
    # Reception only when also given the Pharmacist role).
    "pharmacy.view": (
        "pharmacy",
        "See stock, batches, expiry, reorder and dead-stock lists, adjustments, supplier invoices, "
        "returns, payments and supplier ledgers",
    ),
    "pharmacy.purchases.manage": ("pharmacy", "Enter supplier invoices and record returns to suppliers"),
    "pharmacy.purchases.cancel": ("pharmacy", "Cancel a saved supplier invoice with a reason"),
    "pharmacy.stock.adjust": ("pharmacy", "Adjust stock with a reason"),
    "pharmacy.suppliers.pay": ("pharmacy", "Record, allocate and cancel supplier payments"),
    # F-16: follow-ups (decision 7910169204 on #106, scope 6). Booking from a follow-up also needs
    # ``appointments.manage``; the pharmacist holds none.
    "followups.view": (
        "followups",
        "See the follow-up lists (due, overdue, missed appointments, sessions not booked) and call history",
    ),
    "followups.manage": ("followups", "Book from a follow-up, log calls, close and reopen follow-ups"),
    "followups.create": ("followups", "Add a follow-up by hand and see a journey's follow-ups"),
}

# module -> title shown above its permissions in the matrix editor.
MODULE_TITLES: dict[str, str] = {
    "admin": "Branches, users, roles, settings",
    "appointments": "Appointments",
    "assessments": "Initial assessment",
    "audit": "Activity history",
    "billing": "Billing and payments",
    "checklists": "Checklist templates",
    "consultations": "Doctor consultation",
    "files": "Files",
    "followups": "Follow-ups",
    "journeys": "Treatment journeys",
    "masters": "Masters",
    "migration": "Migration",
    "patients": "Registration and patient profile",
    "pharmacy": "Pharmacy and stock",
}

# code -> the seeded roles (app.modules.access.defaults.SEEDED_ROLES) that get it by default
# (Master PRD §3.2). ``sync-permissions`` grants a code to these roles only in the run that first
# inserts the code, and a newly created seeded role gets all of its defaults; an administrator's
# later changes are never undone.
DEFAULT_ROLES: dict[str, tuple[str, ...]] = {
    "audit.view": ("admin", "manager"),
    # The features that use files grant them to their roles.
    "files.upload": ("admin",),
    "files.view": ("admin",),
    "files.original": ("admin",),
    "admin.users.view": ("admin", "manager"),
    "admin.users.manage": ("admin",),
    "admin.settings.view": ("admin", "manager"),
    "admin.settings.manage": ("admin",),
    "admin.settings.billing": ("admin",),
    "admin.settings.reports": ("admin",),
    "admin.branches.view": ("admin", "manager"),
    "admin.branches.manage": ("admin",),
    "admin.roles.manage": ("admin",),
    "masters.view": ("admin", "manager"),
    "masters.manage": ("admin",),
    "masters.pharmacy.manage": ("admin", "pharmacist"),
    "migration.view": ("admin", "manager"),
    "migration.manage": ("admin",),
    "patients.view": ("admin", "manager", "reception", "doctor", "procedure_staff", "pharmacist"),
    "patients.manage": ("admin", "reception"),
    "patients.close_duplicate": ("admin",),
    "appointments.view": ("admin", "manager", "reception", "doctor", "procedure_staff"),
    "appointments.view_all": ("admin", "manager", "reception", "procedure_staff"),
    "appointments.manage": ("admin", "reception"),
    "appointments.overbook": ("admin", "manager"),
    "appointments.schedule.manage": ("admin", "manager"),
    "journeys.view": ("admin", "manager", "reception", "doctor", "procedure_staff"),
    "journeys.view_all": ("admin", "manager", "reception", "procedure_staff"),
    "journeys.create": ("admin", "doctor"),
    "journeys.edit": ("admin", "doctor"),
    "journeys.close": ("admin", "doctor"),
    "journeys.cancel": ("admin", "doctor"),
    "journeys.reopen": ("admin", "doctor"),
    "journeys.notes.view": ("admin", "manager", "doctor", "procedure_staff"),
    "journeys.notes.create": ("admin", "doctor", "procedure_staff"),
    "journeys.sessions.view": ("admin", "manager", "doctor", "procedure_staff"),
    "journeys.sessions.complete": ("admin", "doctor", "procedure_staff"),
    "assessments.view": ("admin", "manager", "reception", "doctor", "procedure_staff"),
    "assessments.fill": ("admin", "reception", "doctor"),
    "assessments.update": ("admin", "doctor"),
    "checklists.manage": ("admin",),
    "consultations.view": ("admin", "manager", "doctor", "procedure_staff"),
    "consultations.write": ("admin", "doctor"),
    "consultations.amend": ("admin", "doctor"),
    "consultations.amend_all": ("admin",),
    "billing.view": ("admin", "manager", "reception"),
    "billing.print": ("admin", "manager", "reception"),
    "billing.create": ("admin", "reception"),
    "billing.edit": ("admin", "manager", "reception"),
    "billing.collect": ("admin", "reception"),
    "billing.cancel": ("admin", "manager"),
    "billing.refunds.approve": ("admin", "manager"),
    "billing.expenses": ("admin", "manager", "reception"),
    "billing.dayclose": ("admin", "manager", "reception"),
    "billing.dayclose.reopen": ("admin",),
    "pharmacy.view": ("admin", "manager", "pharmacist"),
    "pharmacy.purchases.manage": ("admin", "pharmacist"),
    "pharmacy.purchases.cancel": ("admin", "pharmacist"),
    "pharmacy.stock.adjust": ("admin", "pharmacist"),
    "pharmacy.suppliers.pay": ("admin", "pharmacist"),
    "followups.view": ("admin", "manager", "reception"),
    "followups.manage": ("admin", "reception"),
    "followups.create": ("admin", "reception", "doctor", "procedure_staff"),
}

ACCESS_ATTR = "__access_rule__"


def _actor_dependency() -> Callable[..., Actor]:
    # Imported lazily: auth.deps imports models, which import this module indirectly in tests.
    from app.modules.auth.deps import get_actor

    return get_actor


def require(permission: str) -> Any:
    if permission not in PERMISSIONS:
        raise ValueError(f"Unknown permission {permission!r}: add it to app.core.permissions.PERMISSIONS")

    get_actor = _actor_dependency()

    def dependency(actor: Actor = Depends(get_actor)) -> Actor:
        _refuse_pending_password(actor)
        if not actor.can(permission):
            raise Forbidden("You do not have permission for this action.")
        return actor

    setattr(dependency, ACCESS_ATTR, ("permission", permission))
    return Depends(dependency)


def require_any(*permissions: str) -> Any:
    """One rule that accepts any of ``permissions`` (for a read shown on several screens)."""
    if len(permissions) < 2:
        raise ValueError("require_any needs two or more permissions; use require() for one")
    unknown = [p for p in permissions if p not in PERMISSIONS]
    if unknown:
        raise ValueError(f"Unknown permissions {unknown!r}: add them to app.core.permissions.PERMISSIONS")

    get_actor = _actor_dependency()

    def dependency(actor: Actor = Depends(get_actor)) -> Actor:
        _refuse_pending_password(actor)
        if not any(actor.can(p) for p in permissions):
            raise Forbidden("You do not have permission for this action.")
        return actor

    setattr(dependency, ACCESS_ATTR, ("any_permission", permissions))
    return Depends(dependency)


def _refuse_pending_password(actor: Actor) -> None:
    if actor.must_change_password:
        raise Forbidden(
            "Please change your temporary password before continuing.", code="password_change_required"
        )


def signed_in(*, allow_pending_password: bool = False) -> Any:
    """Any signed-in user. ``allow_pending_password`` only for the own profile, sign-out and
    change-password routes, which a user with a temporary password must still reach."""
    get_actor = _actor_dependency()

    def dependency(actor: Actor = Depends(get_actor)) -> Actor:
        if not allow_pending_password:
            _refuse_pending_password(actor)
        return actor

    setattr(dependency, ACCESS_ATTR, ("signed_in", None))
    return Depends(dependency)


def public() -> Any:
    def dependency() -> None:
        return None

    setattr(dependency, ACCESS_ATTR, ("public", None))
    return Depends(dependency)
