"""Admin › Activity history: a read-only search of the audit log (F-21-T02; REQ-AUD-002,
AC-NTF-02, BR-NTF-060; Master PRD §10.2.4 "User activity").

Nothing here writes: the audit log is written only by the F-01 audit service, and a database
trigger refuses any change or delete. Rows are limited to the viewer's organisation and branches
through ``scoped``; rows that belong to no branch (sign-in events) are shown only to viewers with
every branch.

Activity types: one per audit action, plus the types of §10.2.4. A §10.2.4 type is a filter on the
action and the table; the types whose records do not exist yet (bills F-11, stock and items F-14)
show no rows until their feature writes them, with the action and table named here.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, Select, and_, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.core.request_context import Actor
from app.core.scoping import scoped
from app.modules.access.models import AppUser, UserBranch
from app.modules.audit.models import AuditLog
from app.modules.org.models import Branch
from app.modules.settings.service import get_setting


@dataclass(frozen=True)
class ActivityType:
    code: str
    label: str
    actions: tuple[str, ...] = ()
    tables: tuple[str, ...] = ()


# The actions the audit service and the features' record_event calls write today.
_ACTION_TYPES = (
    ActivityType("insert", "Created", ("insert",)),
    ActivityType("update", "Changed", ("update",)),
    ActivityType("delete", "Deleted", ("delete",)),
    ActivityType("deactivate", "Deactivated", ("deactivate",)),
    ActivityType("reactivate", "Reactivated", ("reactivate",)),
    ActivityType("sign_in", "Signed in", ("sign_in",)),
    ActivityType("sign_out", "Signed out", ("sign_out",)),
    ActivityType("sign_in_failed", "Sign-in failed", ("sign_in_failed",)),
    ActivityType("sign_in_refused_locked", "Sign-in refused: account locked", ("sign_in_refused_locked",)),
    ActivityType("sign_in_refused_inactive", "Sign-in refused: account off", ("sign_in_refused_inactive",)),
    ActivityType("account_locked", "Account locked", ("account_locked",)),
    ActivityType("password_changed", "Password changed", ("password_changed",)),
    ActivityType("password_change_failed", "Password change failed", ("password_change_failed",)),
    ActivityType(
        "password_change_refused_locked",
        "Password change refused: account locked",
        ("password_change_refused_locked",),
    ),
    ActivityType("password_reset", "Password reset by an administrator", ("password_reset",)),
    ActivityType("permissions_change", "Role permissions changed", ("permissions_change",)),
    ActivityType("file_viewed", "File viewed", ("file_viewed",)),
    ActivityType(
        "patient_saved_despite_duplicate",
        "Patient saved despite possible duplicates",
        ("patient_saved_despite_duplicate",),
    ),
    ActivityType(
        "patient_closed_as_duplicate", "Patient closed as a duplicate", ("patient_closed_as_duplicate",)
    ),
    ActivityType("patient_reopened", "Patient reopened", ("patient_reopened",)),
    # F-08: an extra patient added to a taken slot (PRD #55 req. 11, 22).
    ActivityType("appointment_overbooked", "Appointment overbooked", ("appointment_overbooked",)),
    # F-11: a copy of a bill, receipt, refund note or day close printed or downloaded (REQ-PRT-008).
    ActivityType("document_printed", "Document printed", ("insert",), ("document_print",)),
)

# Master PRD §10.2.4 "User activity" types.
_SECTION_TYPES = (
    ActivityType("bill_edited", "Bill edited", ("update",), ("bill",)),
    ActivityType("bill_cancelled", "Bill cancelled", ("cancel",), ("bill",)),
    # F-14 (tech spec #86 §Audit): stock is edited only through a stock adjustment.
    ActivityType("stock_edited", "Stock edited", ("insert",), ("stock_adjustment",)),
    ActivityType("item_deleted", "Item deleted", ("delete", "deactivate"), ("item",)),
    ActivityType("purchase_return", "Purchase return", ("insert",), ("purchase_return",)),
    ActivityType("user_type_changed", "User type changed", (), ("user_role",)),
    ActivityType("branch_access_changed", "Branch access changed", (), ("user_branch",)),
)

TYPES: dict[str, ActivityType] = {t.code: t for t in (*_ACTION_TYPES, *_SECTION_TYPES)}

# Readable names of the audited tables built so far; later features add theirs.
TABLE_LABELS: dict[str, str] = {
    "organisation": "Organisation",
    "branch": "Branch",
    "department": "Department",
    "app_user": "User",
    "role": "Role",
    "role_permission": "Role permission",
    "user_role": "User role",
    "user_branch": "User branch",
    "user_department": "User department",
    "stored_file": "File",
    # F-06: patients and visits.
    "patient": "Patient",
    "visit": "Visit",
    "patient_ledger": "Patient ledger",
    "patient_document": "Patient document",
    # F-08: appointments.
    "appointment": "Appointment",
    "appointment_status_event": "Appointment history",
    "holiday": "Clinic holiday",
    "doctor_leave": "Doctor leave",
    # F-10: treatment journeys.
    "treatment_journey": "Treatment journey",
    "journey_note": "Journey note",
    "journey_session": "Journey session",
    "journey_event": "Journey history",
    # F-07: checklist templates and initial assessments.
    "checklist_template": "Checklist template",
    "checklist_template_version": "Checklist version",
    "checklist_question": "Checklist question",
    "checklist_option": "Checklist option",
    "assessment": "Initial assessment",
    "assessment_version": "Assessment version",
    "assessment_selection": "Assessment choice",
    "assessment_answer": "Assessment answer",
    "assessment_answer_option": "Assessment answer option",
    # F-09: consultations.
    "consultation": "Consultation",
    "consultation_version": "Consultation version",
    "consultation_journey": "Consultation journey",
    "consultation_vital": "Consultation vital",
    "consultation_diagnosis": "Consultation diagnosis",
    "consultation_procedure": "Procedure recommendation",
    "prescription": "Prescription",
    "prescription_line": "Prescription line",
    "investigation_order": "Investigation advised",
    "follow_up": "Follow-up",
    "voice_note": "Notes field",
    "voice_note_text": "Notes version",
    # F-11: billing, payments and bill prints.
    "bill": "Bill",
    "bill_line": "Bill line",
    "bill_version": "Bill version",
    "payment": "Payment",
    "payment_mode_line": "Payment mode line",
    "payment_allocation": "Payment applied to a bill",
    "refund": "Refund",
    "expense_head": "Expense head",
    "expense": "Expense",
    "day_close": "Day close",
    "document_print": "Document printed",
    # F-14: pharmacy purchasing and stock.
    "medicine_batch": "Stock batch",
    "stock_movement": "Stock movement",
    "stock_adjustment": "Stock adjustment",
    "stock_snapshot": "Daily stock snapshot",
    "supplier_invoice": "Supplier invoice",
    "supplier_invoice_line": "Supplier invoice line",
    "purchase_return": "Purchase return",
    "supplier_payment": "Supplier payment",
    "supplier_payment_allocation": "Supplier payment allocation",
    "supplier_ledger": "Supplier ledger entry",
    # F-16: follow-ups.
    "follow_up_call": "Follow-up call",
    "call_outcome": "Call outcome",
}


def type_label(action: str) -> str:
    spec = TYPES.get(action)
    return spec.label if spec else action.replace("_", " ").capitalize()


def table_label(table: str | None) -> str | None:
    if table is None:
        return None
    return TABLE_LABELS.get(table, table.replace("_", " ").capitalize())


def _type_condition(code: str) -> ColumnElement[bool]:
    spec = TYPES[code]
    parts: list[ColumnElement[bool]] = []
    if spec.actions:
        parts.append(AuditLog.action.in_(spec.actions))
    if spec.tables:
        parts.append(AuditLog.table_name.in_(spec.tables))
    return and_(*parts)


@dataclass(frozen=True)
class Filters:
    date_from: date | None = None
    date_to: date | None = None
    type: str | None = None
    user_id: int | None = None
    table: str | None = None
    record_id: str | None = None
    branch_id: int | None = None


@dataclass
class Row:
    log: AuditLog
    user_name: str | None
    branch_code: str | None
    branch_name: str | None


@dataclass
class Page:
    items: Sequence[Row]
    total: int
    page: int
    page_size: int


def _zone(db: Session, actor: Actor, branch_id: int | None) -> ZoneInfo:
    """Dates are the clinic's calendar days: the time zone of the branch searched, else of the
    active branch, else the organisation's setting."""
    branch = branch_id or actor.active_branch_id
    name = None
    if branch is not None:
        name = db.scalar(
            select(Branch.time_zone).where(
                Branch.id == branch, Branch.organisation_id == actor.organisation_id
            )
        )
    return ZoneInfo(name or get_setting("org.time_zone", organisation_id=actor.organisation_id, db=db))


def _query(db: Session, actor: Actor, f: Filters) -> Select[AuditLog]:
    query = scoped(select(AuditLog), AuditLog, actor, branch_id=f.branch_id)
    zone = _zone(db, actor, f.branch_id)
    if f.date_from is not None:
        query = query.where(AuditLog.occurred_at >= datetime.combine(f.date_from, time.min, zone))
    if f.date_to is not None:
        end = datetime.combine(f.date_to + timedelta(days=1), time.min, zone)
        query = query.where(AuditLog.occurred_at < end)
    if f.type is not None:
        query = query.where(_type_condition(f.type))
    if f.user_id is not None:
        query = query.where(AuditLog.user_id == f.user_id)
    if f.table is not None:
        query = query.where(AuditLog.table_name == f.table)
    if f.record_id is not None:
        query = query.where(AuditLog.record_id == f.record_id)
    return query


def search(db: Session, actor: Actor, filters: Filters, *, page: int, page_size: int) -> Page:
    """Newest first. Every filter given must hold."""
    query = _query(db, actor, filters)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    ids = query.with_only_columns(AuditLog.id).order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc())
    ids = ids.offset((page - 1) * page_size).limit(page_size)
    user = aliased(AppUser)
    rows = db.execute(
        select(AuditLog, user.full_name, Branch.code, Branch.name)
        .outerjoin(user, and_(user.id == AuditLog.user_id, user.organisation_id == AuditLog.organisation_id))
        .outerjoin(
            Branch, and_(Branch.id == AuditLog.branch_id, Branch.organisation_id == AuditLog.organisation_id)
        )
        .where(AuditLog.id.in_(ids.scalar_subquery()))
        .order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc())
    ).all()
    items = [Row(log, name or log.actor_name, code, bname) for log, name, code, bname in rows]
    return Page(items, total, page, page_size)


def describe(log: AuditLog) -> str:
    """The row's own description, or a readable line for an automatic row."""
    if log.description:
        return log.description
    record = record_label(log)
    return f"{type_label(log.action)} {record}" if record else type_label(log.action)


def record_label(log: AuditLog) -> str | None:
    label = table_label(log.table_name)
    if label is None:
        return None
    return f"{label} #{log.record_id}" if log.record_id else label


def options(db: Session, actor: Actor) -> dict[str, Any]:
    """Choices for the search: types, the users and branches the viewer can see, and tables."""
    users = select(AppUser.id, AppUser.full_name).where(AppUser.organisation_id == actor.organisation_id)
    if not actor.all_branches:
        users = users.where(
            or_(
                AppUser.id == actor.user_id,
                AppUser.id.in_(
                    select(UserBranch.user_id).where(
                        UserBranch.organisation_id == actor.organisation_id,
                        UserBranch.branch_id.in_(actor.branch_ids),
                        UserBranch.is_active.is_(True),
                    )
                ),
            )
        )
    branches = select(Branch.id, Branch.code, Branch.name).where(
        Branch.organisation_id == actor.organisation_id
    )
    if not actor.all_branches:
        branches = branches.where(Branch.id.in_(actor.branch_ids))
    return {
        "types": [{"code": t.code, "label": t.label} for t in TYPES.values()],
        "users": [{"id": i, "full_name": n} for i, n in db.execute(users.order_by(AppUser.full_name))],
        "branches": [
            {"id": i, "code": c, "name": n} for i, c, n in db.execute(branches.order_by(Branch.code))
        ],
        "tables": [
            {"code": c, "label": label} for c, label in sorted(TABLE_LABELS.items(), key=lambda x: x[1])
        ],
    }
