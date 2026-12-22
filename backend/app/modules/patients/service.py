"""Patients: search, the duplicate check and the read side (F-06-T1; PRD #44 req. 1, 2, 3, 9, 12),
registration, edit, opening a visit, the charges preview and the OP slip (F-06-T2; PRD #44 req. 4
to 8), closing a duplicate into the kept patient and reopening it (F-06-T3; PRD #44 req. 10;
REQ-REG-009) (tech spec #44 §Architecture).

Every query goes through ``scoped`` (inv#2) and keeps only patients of clinic branches: patients of
outside locations are F-19's and are never searched, matched or read here (REQ-LOC-007). Search and
duplicate-check text arrives in a request body and is never logged (tech spec §Security).
"""

import hashlib
import re
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, Select, and_, case, extract, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, NotFound
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.core.versioning import check_version
from app.modules.appointments.models import Appointment
from app.modules.audit.service import record_event
from app.modules.consultations.models import FollowUp
from app.modules.files.service import FileLink, issue_link
from app.modules.masters.models.billing import ReferralAgent
from app.modules.masters.models.clinical import DocumentType
from app.modules.masters.models.doctors import Doctor, DoctorBranch
from app.modules.masters.models.lists import AppointmentType, EnquirySource, Gender
from app.modules.masters.models.pharmacy import Country
from app.modules.masters.service import active_options
from app.modules.org.models import Branch, Department
from app.modules.patients import rules
from app.modules.patients.models import Patient, PatientDocument, PatientLedger, Visit
from app.modules.patients.schemas import ChargesIn, CloseIn, PatientEditIn, RegisterIn, ReopenIn, VisitIn
from app.modules.settings import numbering
from app.modules.settings.numbering import next_number
from app.modules.settings.printing import paper_size, print_header
from app.modules.settings.service import get_setting

CLINIC = "clinic"
FILTERS = ("all", "new_30_days", "closed")
NEW_PATIENT_DAYS = 30  # the "New in 30 days" filter of Reception › Patients (prototype)
SEARCH_MIN_DIGITS = 4
# A technical guard on one duplicate-check answer, not a business value.
MAX_CANDIDATES = 50
SAME_MOBILE = "same_mobile"
SIMILAR_NAME = "similar_name_same_dob"
_SEARCH_SPACING = re.compile(r"[\s+\-]")


# --- Shared parts ---------------------------------------------------------------------------------


def page_size(db: Session, actor: Actor) -> int:
    return int(get_setting("patients.page_size", organisation_id=actor.organisation_id, db=db))


def clinic_patients(actor: Actor) -> Select[Patient]:
    """The patients the actor may see: their organisation and branches, clinic branches only."""
    query = select(Patient).join(Branch, Branch.id == Patient.branch_id).where(Branch.kind == CLINIC)
    return scoped(query, Patient, actor)


def open_patients(actor: Actor) -> Select[Patient]:
    """Visible, active patients that are not closed as duplicates (search and duplicate candidates)."""
    return clinic_patients(actor).where(Patient.is_active.is_(True), Patient.closed_into_id.is_(None))


def get_visible(db: Session, actor: Actor, patient_id: int) -> Patient:
    """A patient by id, or 404 when it is of another organisation, branch or an outside location."""
    patient = db.scalar(clinic_patients(actor).where(Patient.id == patient_id))
    if patient is None:
        raise NotFound("Record not found.")
    return patient


def _names(db: Session, model: Any, ids: Iterable[int | None]) -> dict[int, str]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    return dict(db.execute(select(model.id, model.name).where(model.id.in_(wanted))).all())


def _last_visits(db: Session, actor: Actor, patient_ids: Sequence[int]) -> dict[int, dict[str, Any]]:
    if not patient_ids:
        return {}
    query = (
        select(Visit.patient_id, Visit.visited_at, Doctor.name)
        .join(Doctor, Doctor.id == Visit.doctor_id)
        .where(Visit.patient_id.in_(patient_ids), Visit.is_active.is_(True))
        .distinct(Visit.patient_id)
        .order_by(Visit.patient_id, Visit.visited_at.desc(), Visit.id.desc())
    )
    return {
        pid: {"visited_at": at, "doctor": doctor}
        for pid, at, doctor in db.execute(scoped(query, Visit, actor))
    }


def _links(db: Session, actor: Actor, ids: Iterable[int | None]) -> dict[int, dict[str, Any]]:
    """Number and name of visible patients by id (the closed-duplicate links)."""
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = db.scalars(clinic_patients(actor).where(Patient.id.in_(wanted))).all()
    return {p.id: {"id": p.id, "patient_number": p.patient_number, "full_name": p.full_name} for p in rows}


def _rows(db: Session, actor: Actor, patients: Sequence[Patient]) -> list[dict[str, Any]]:
    days = {b: branch_today(db, actor.organisation_id, b) for b in {p.branch_id for p in patients}}
    genders = _names(db, Gender, (p.gender_id for p in patients))
    visits = _last_visits(db, actor, [p.id for p in patients])
    kept = _links(db, actor, (p.closed_into_id for p in patients))
    return [
        {
            "id": p.id,
            "patient_number": p.patient_number,
            "title": p.title,
            "full_name": p.full_name,
            "age": rules.age_on(p.date_of_birth, days[p.branch_id]),
            "dob_is_estimated": p.dob_is_estimated,
            "gender": genders.get(p.gender_id) if p.gender_id is not None else None,
            "mobile": p.mobile,
            "branch_id": p.branch_id,
            "registered_at": p.registered_at,
            "last_visit": visits.get(p.id),
            "closed_into": kept.get(p.closed_into_id) if p.closed_into_id is not None else None,
        }
        for p in patients
    ]


# --- Search (PRD req. 1; REQ-REG-001, BR-REG-005) -------------------------------------------------


def text_condition(text: str) -> tuple[ColumnElement[bool], list[ColumnElement[int]]]:
    """The match condition for the typed text and its ordering keys: the exact patient number
    first, then names that start with the text."""
    digits = _SEARCH_SPACING.sub("", text)
    if digits.isascii() and digits.isdigit() and len(digits) >= SEARCH_MIN_DIGITS:
        parts = [
            Patient.mobile.contains(digits, autoescape=True),
            Patient.patient_number.endswith(digits, autoescape=True),
        ]
        normalised = rules.normalise_mobile(text)
        if normalised is not None:
            parts.append(Patient.mobile == normalised)
        return or_(*parts), [case((Patient.patient_number == digits, 0), else_=1)]
    words = text.split()
    condition = or_(
        Patient.patient_number.istartswith(text, autoescape=True),
        and_(*[Patient.full_name.icontains(word, autoescape=True) for word in words]),
    )
    return condition, [
        case((func.lower(Patient.patient_number) == text.lower(), 0), else_=1),
        case((Patient.full_name.istartswith(text, autoescape=True), 0), else_=1),
    ]


def search(db: Session, actor: Actor, *, q: str, filter: str = "all", page: int = 1) -> dict[str, Any]:
    if filter == "closed":
        query = clinic_patients(actor).where(Patient.is_active.is_(True), Patient.closed_into_id.isnot(None))
    else:
        query = open_patients(actor)
    if filter == "new_30_days":
        query = query.where(Patient.registered_at >= datetime.now(UTC) - timedelta(days=NEW_PATIENT_DAYS))
    text = q.strip()
    order: list[ColumnElement[int]] = []
    if text:
        condition, order = text_condition(text)
        query = query.where(condition)
    total = int(db.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0)
    last = (
        scoped(select(Visit.patient_id, func.max(Visit.visited_at).label("last_at")), Visit, actor)
        .where(Visit.is_active.is_(True))
        .group_by(Visit.patient_id)
        .subquery()
    )
    size = page_size(db, actor)
    query = (
        query.outerjoin(last, last.c.patient_id == Patient.id)
        .order_by(*order, last.c.last_at.desc().nulls_last(), func.lower(Patient.full_name), Patient.id)
        .offset((page - 1) * size)
        .limit(size)
    )
    patients = db.scalars(query).all()
    return {"items": _rows(db, actor, patients), "total": total, "page": page, "page_size": size}


# --- Duplicate check (PRD req. 2; BR-REG-006, AC-REG-01) -----------------------------------------


def find_possible_duplicates(
    db: Session,
    actor: Actor,
    *,
    mobile: str | None,
    full_name: str | None,
    date_of_birth: date | None,
    dob_is_estimated: bool,
    exclude_id: int | None = None,
) -> list[dict[str, Any]]:
    """Open, active clinic patients the actor can see with the same normalised mobile, or a similar
    name (``rules.similar_names``) with the same date of birth (``rules.same_birth``). The one
    authority for the live check and, from F-06-T2, the save."""
    base = open_patients(actor)
    if exclude_id is not None:
        base = base.where(Patient.id != exclude_id)
    reasons: dict[int, list[str]] = {}
    found: dict[int, Patient] = {}

    normalised = rules.normalise_mobile(mobile)
    if normalised is not None:
        for p in db.scalars(
            base.where(Patient.mobile == normalised).order_by(Patient.id).limit(MAX_CANDIDATES)
        ):
            found[p.id] = p
            reasons.setdefault(p.id, []).append(SAME_MOBILE)

    if date_of_birth is not None and rules.normalise_name(full_name):
        year = date_of_birth.year
        in_year = extract("year", Patient.date_of_birth) == year
        if dob_is_estimated:
            by_birth: ColumnElement[bool] = in_year
        else:
            by_birth = or_(Patient.date_of_birth == date_of_birth, and_(Patient.dob_is_estimated, in_year))
        candidates = db.scalars(
            base.where(
                Patient.date_of_birth >= date(year, 1, 1),
                Patient.date_of_birth <= date(year, 12, 31),
                by_birth,
            ).order_by(Patient.id)
        )
        for p in candidates:
            if not rules.same_birth(p.date_of_birth, p.dob_is_estimated, date_of_birth, dob_is_estimated):
                continue
            if not rules.similar_names(p.full_name, full_name):
                continue
            found.setdefault(p.id, p)
            reasons.setdefault(p.id, []).append(SIMILAR_NAME)
            if len(found) >= MAX_CANDIDATES:
                break

    ordered = sorted(found.values(), key=lambda p: (SAME_MOBILE not in reasons[p.id], p.patient_number))
    rows = _rows(db, actor, ordered[:MAX_CANDIDATES])
    for row in rows:
        row["reasons"] = reasons[row["id"]]
    return rows


def branch_zone(db: Session, organisation_id: int, branch_id: int | None) -> str:
    """The branch's time zone, or the organisation's (setting ``org.time_zone``) when no branch is
    given or it has none (Dates are the branch's; also used by appointments, F-08)."""
    zone = None
    if branch_id is not None:
        zone = db.scalar(
            select(Branch.time_zone).where(Branch.id == branch_id, Branch.organisation_id == organisation_id)
        )
    if not zone:
        zone = str(get_setting("org.time_zone", organisation_id=organisation_id, db=db))
    return zone


def branch_today(
    db: Session, organisation_id: int, branch_id: int | None, *, now: datetime | None = None
) -> date:
    """Today in the branch's time zone, or the organisation's (setting ``org.time_zone``) when no
    branch is given (review #45 F3: ages and dates of birth count on the branch's local date)."""
    zone = branch_zone(db, organisation_id, branch_id)
    return (now or datetime.now(UTC)).astimezone(ZoneInfo(zone)).date()


def birth_from_input(
    db: Session, actor: Actor, *, date_of_birth: date | None, age: int | None
) -> tuple[date | None, bool]:
    """A date of birth given, or one worked out from an age (estimated)."""
    if date_of_birth is not None:
        return date_of_birth, False
    if age is not None:
        today = branch_today(db, actor.organisation_id, actor.active_branch_id)
        return rules.date_of_birth_from_age(age, today), True
    return None, False


# --- Details, visits and documents (PRD req. 3, 9; inv#12) ---------------------------------------


def _opening_balance(db: Session, actor: Actor, patient_id: int) -> str | None:
    amount = db.scalar(
        scoped(select(PatientLedger.amount), PatientLedger, actor).where(
            PatientLedger.patient_id == patient_id,
            PatientLedger.entry_kind == "opening_balance",
            PatientLedger.is_active.is_(True),
        )
    )
    return None if amount is None else str(amount)


def _documents(db: Session, actor: Actor, patient_id: int) -> list[dict[str, Any]]:
    rows = db.scalars(
        scoped(select(PatientDocument), PatientDocument, actor)
        .where(PatientDocument.patient_id == patient_id, PatientDocument.is_active.is_(True))
        .order_by(PatientDocument.document_date.desc().nulls_last(), PatientDocument.id.desc())
    ).all()
    types = _names(db, DocumentType, (d.document_type_id for d in rows))
    return [
        {
            "id": d.id,
            "title": d.title,
            "document_type_id": d.document_type_id,
            "document_type": types.get(d.document_type_id) if d.document_type_id is not None else None,
            "document_date": d.document_date,
            "notes": d.notes,
        }
        for d in rows
    ]


def details(db: Session, actor: Actor, patient_id: int) -> dict[str, Any]:
    p = get_visible(db, actor, patient_id)
    today = branch_today(db, actor.organisation_id, p.branch_id)

    def name_of(model: Any, value: int | None) -> str | None:
        return _names(db, model, [value]).get(value) if value is not None else None

    closed_records = db.scalars(
        clinic_patients(actor).where(Patient.closed_into_id == p.id).order_by(Patient.patient_number)
    ).all()
    return {
        "id": p.id,
        "patient_number": p.patient_number,
        "title": p.title,
        "full_name": p.full_name,
        "mobile": p.mobile,
        "alternate_phone": p.alternate_phone,
        "date_of_birth": p.date_of_birth,
        "dob_is_estimated": p.dob_is_estimated,
        "age": rules.age_on(p.date_of_birth, today),
        "gender_id": p.gender_id,
        "gender": name_of(Gender, p.gender_id),
        "email": p.email,
        "address": p.address,
        "country_id": p.country_id,
        "country": name_of(Country, p.country_id),
        "notes": p.notes,
        "enquiry_source_id": p.enquiry_source_id,
        "enquiry_source": name_of(EnquirySource, p.enquiry_source_id),
        "referral_agent_id": p.referral_agent_id,
        "referral_agent": name_of(ReferralAgent, p.referral_agent_id),
        "referred_by": p.referred_by,
        "first_visit_date": p.first_visit_date,
        "registered_at": p.registered_at,
        "branch_id": p.branch_id,
        "is_active": p.is_active,
        "version": p.version,
        "opening_balance": _opening_balance(db, actor, p.id),
        "closed_into": _links(db, actor, [p.closed_into_id]).get(p.closed_into_id)
        if p.closed_into_id is not None
        else None,
        "closed_at": p.closed_at,
        "closed_by": p.closed_by,
        "closed_reason": p.closed_reason,
        "closed_records": [
            {"id": c.id, "patient_number": c.patient_number, "full_name": c.full_name} for c in closed_records
        ],
        "documents": _documents(db, actor, p.id),
    }


def visits(db: Session, actor: Actor, patient_id: int, *, page: int = 1) -> dict[str, Any]:
    patient = get_visible(db, actor, patient_id)
    base = scoped(select(Visit), Visit, actor).where(
        Visit.patient_id == patient.id, Visit.is_active.is_(True)
    )
    total = int(db.scalar(select(func.count()).select_from(base.subquery())) or 0)
    size = page_size(db, actor)
    # F-16 (REQ-FUP-006): the follow-up the visit's appointment was booked from, if any.
    follow_up = (
        select(FollowUp.id)
        .join(Appointment, Appointment.id == FollowUp.appointment_id)
        .where(Appointment.visit_id == Visit.id)
        .limit(1)
        .correlate(Visit)
        .scalar_subquery()
    )
    rows = db.execute(
        base.add_columns(Doctor.name, Branch.name, Department.name, AppointmentType.name, follow_up)
        .join(Doctor, Doctor.id == Visit.doctor_id)
        .join(Branch, Branch.id == Visit.branch_id)
        .outerjoin(Department, Department.id == Visit.department_id)
        .outerjoin(AppointmentType, AppointmentType.id == Visit.appointment_type_id)
        .order_by(Visit.visited_at.desc(), Visit.id.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    items = [
        {
            "id": v.id,
            "visit_number": v.visit_number,
            "visited_at": v.visited_at,
            "doctor_id": v.doctor_id,
            "doctor": doctor,
            "branch_id": v.branch_id,
            "branch": branch,
            "department_id": v.department_id,
            "department": department,
            "appointment_type_id": v.appointment_type_id,
            "visit_type": visit_type,
            "consultation_fee_due": str(v.consultation_fee_due),
            "registration_fee_due": str(v.registration_fee_due),
            "follow_up_id": follow_up_id,
        }
        for v, doctor, branch, department, visit_type, follow_up_id in rows
    ]
    return {"items": items, "total": total, "page": page, "page_size": size}


def document_link(
    db: Session, actor: Actor, patient_id: int, document_id: int, *, api_prefix: str
) -> FileLink:
    """A signed, expiring link to a patient's document after the patient's scope check (inv#12)."""
    patient = get_visible(db, actor, patient_id)
    document = db.scalar(
        scoped(select(PatientDocument), PatientDocument, actor).where(
            PatientDocument.id == document_id,
            PatientDocument.patient_id == patient.id,
            PatientDocument.is_active.is_(True),
        )
    )
    if document is None:
        raise NotFound("Record not found.")
    return issue_link(db, actor, document.stored_file_id, variant="view", api_prefix=api_prefix)


# --- Registration options -------------------------------------------------------------------------


def _option(row: Any) -> dict[str, Any]:
    return {"id": row.id, "name": row.name, "system_code": getattr(row, "system_code", None)}


def options(db: Session, actor: Actor) -> dict[str, Any]:
    """The pickers of Reception › Register: masters of the organisation, and the doctors and
    departments of the active branch."""
    branch_id = actor.active_branch_id
    doctors: list[dict[str, Any]] = []
    departments: list[dict[str, Any]] = []
    if branch_id is not None:
        links = scoped(select(DoctorBranch.doctor_id), DoctorBranch, actor, branch_id=branch_id).where(
            DoctorBranch.is_active.is_(True)
        )
        doctors = [
            {"id": d.id, "name": d.name, "department_id": d.department_id}
            for d in db.scalars(
                select(Doctor)
                .where(
                    Doctor.organisation_id == actor.organisation_id,
                    Doctor.is_active.is_(True),
                    Doctor.id.in_(links),
                )
                .order_by(func.lower(Doctor.name))
            )
        ]
        departments = [
            {"id": d.id, "name": d.name}
            for d in db.scalars(
                scoped(select(Department), Department, actor, branch_id=branch_id)
                .where(Department.is_active.is_(True))
                .order_by(func.lower(Department.name))
            )
        ]
    return {
        "genders": [_option(r) for r in active_options(db, actor, "genders")],
        "enquiry_sources": [_option(r) for r in active_options(db, actor, "enquiry-sources")],
        "referral_agents": [_option(r) for r in active_options(db, actor, "referral-agents")],
        "countries": [_option(r) for r in active_options(db, actor, "countries")],
        "appointment_types": [_option(r) for r in active_options(db, actor, "appointment-types")],
        "doctors": doctors,
        "departments": departments,
        "page_size": page_size(db, actor),
        "close_duplicates": close_duplicates_on(db, actor.organisation_id),
    }


# --- Registration, edit, visits, charges and the OP slip (F-06-T2; PRD #44 req. 4 to 8) ----------
#
# Writes run in the caller's transaction (``run_once`` or the route commits) inside a savepoint, so a
# refused save gives back the patient and OP numbers it took (inv#17). Uniqueness of the numbers is
# checked in code before the row is written, so PostgreSQL's own message (which can quote the value)
# is not reached; a race past the check still answers a clean 409.

PATIENT_SERIES = "patient"
VISIT_SERIES = "visit"
SLIP_PRINT = "consultation_bill"  # the OP ticket / consultation bill paper size (§10.1.1)
CONSULTATION = "consultation"  # the locked visit type (F-04)
DUPLICATE_SAVED = "patient_saved_despite_duplicate"
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# The order in which missing required fields are named (REQ-REG-008, VR-005 to VR-011).
REQUIRED = (
    ("full_name", "Name"),
    ("mobile", "Mobile"),
    ("gender_id", "Gender"),
    ("date_of_birth", "Age or date of birth"),
)
_MASTER_FIELDS: dict[str, Any] = {
    "gender_id": Gender,
    "country_id": Country,
    "enquiry_source_id": EnquirySource,
    "referral_agent_id": ReferralAgent,
}
_TEXT_FIELDS = ("title", "full_name", "email", "address", "notes", "referred_by")


def _required(field: str, label: str) -> AppError:
    return AppError(f"{label} is required.", code="required", status_code=422, field=field)


def _invalid(message: str, field: str, code: str = "invalid_value") -> AppError:
    return AppError(message, code=code, status_code=422, field=field)


def active_clinic_branch(db: Session, actor: Actor) -> Branch:
    """The actor's active branch, which must be a clinic: outside-location patients and visits are
    F-19's (REQ-LOC-007)."""
    if actor.active_branch_id is None:
        raise AppError("Choose a branch first.", code="branch_required", status_code=422)
    branch = db.scalar(
        select(Branch).where(
            Branch.id == actor.active_branch_id,
            Branch.organisation_id == actor.organisation_id,
            Branch.is_active.is_(True),
        )
    )
    if branch is None:
        raise NotFound("Record not found.")
    if branch.kind != CLINIC:
        raise Conflict(
            "Patients and visits of an outside location are not registered here.", code="outside_location"
        )
    return branch


def _active_master(db: Session, actor: Actor, model: Any, row_id: int) -> bool:
    return (
        db.scalar(
            select(model.id).where(
                model.id == row_id,
                model.organisation_id == actor.organisation_id,
                model.is_active.is_(True),
            )
        )
        is not None
    )


def _clean(db: Session, actor: Actor, given: dict[str, Any], today: date) -> dict[str, Any]:
    """The column values of the patient fields given: text trimmed (blank is empty), phones
    normalised (VR-006), an age turned into an estimated date of birth, master values checked."""
    values: dict[str, Any] = {}
    for field in _TEXT_FIELDS:
        if field in given:
            text = given[field]
            values[field] = text.strip() or None if isinstance(text, str) else None
    for field, code in (("mobile", "invalid_mobile"), ("alternate_phone", "invalid_phone")):
        if field not in given:
            continue
        raw = given[field]
        if raw is None or not raw.strip():
            values[field] = None
            continue
        normalised = rules.normalise_mobile(raw)
        if normalised is None:
            raise _invalid("Enter a 10-digit mobile number, or + and the country code.", field, code)
        values[field] = normalised
    if values.get("email") is not None and not _EMAIL.match(values["email"]):
        raise _invalid("Enter a valid email address.", "email", "invalid_email")
    if given.get("age") is not None and given.get("date_of_birth") is None:
        values["date_of_birth"] = rules.date_of_birth_from_age(given["age"], today)
        values["dob_is_estimated"] = True
    elif "date_of_birth" in given:
        born = given["date_of_birth"]
        if born is not None and born > today:
            raise _invalid("A date of birth cannot be in the future.", "date_of_birth")
        values["date_of_birth"] = born
        values["dob_is_estimated"] = False
    for field, model in _MASTER_FIELDS.items():
        if field in given:
            row_id = given[field]
            if row_id is not None and not _active_master(db, actor, model, row_id):
                raise _invalid("Choose a value from the list.", field)
            values[field] = row_id
    return values


def _check_required(values: dict[str, Any]) -> None:
    for field, label in REQUIRED:
        if values.get(field) is None:
            raise _required(field, label)


def _possible_duplicates(items: list[dict[str, Any]]) -> Conflict:
    return Conflict(
        "Possible duplicates of this patient were found. Choose one of them, or confirm that the "
        "patient is new.",
        code="possible_duplicates",
        details={"items": items},
    )


def lock_mobile(db: Session, organisation_id: int, mobile: str | None) -> None:
    """Hold a transaction lock on (organisation, normalised mobile) until commit, so two saves with
    the same mobile run their duplicate check and insert one after the other: the second one sees
    the first one's patient (Verify R1). The key is a hash worked out here, so the mobile itself
    is never sent to the database for the lock."""
    if mobile is None:
        return
    digest = hashlib.blake2b(f"patient.mobile:{organisation_id}:{mobile}".encode(), digest_size=8).digest()
    db.execute(select(func.pg_advisory_xact_lock(int.from_bytes(digest, "big", signed=True))))


def _flush(db: Session, conflict: AppError) -> None:
    """Flush; a uniqueness race past the checks answers ``conflict``, never the database's text."""
    try:
        with db.begin_nested():
            db.flush()
    except IntegrityError as exc:
        if getattr(exc.orig, "sqlstate", None) == "23505":
            raise conflict from None
        raise AppError(
            "A value is not valid for this record.", code="invalid_value", status_code=422
        ) from None


def _number_in_use(label: str, code: str) -> Conflict:
    return Conflict(
        f"The next number of the {label} series is already in use. An administrator raises the next "
        f"number in Settings › Numbering.",
        code=code,
    )


# --- Opening a visit (PRD req. 7; REQ-REG-007, BR-REG-008) ---------------------------------------


@dataclass(frozen=True)
class VisitPlan:
    doctor: Doctor
    department_id: int | None
    appointment_type_id: int | None


def doctor_at_branch(db: Session, actor: Actor, branch: Branch, doctor_id: int, field: str) -> Doctor:
    """An active doctor of the organisation with an active link to ``branch``."""
    doctor = db.scalar(
        select(Doctor)
        .join(DoctorBranch, DoctorBranch.doctor_id == Doctor.id)
        .where(
            Doctor.id == doctor_id,
            Doctor.organisation_id == actor.organisation_id,
            Doctor.is_active.is_(True),
            DoctorBranch.branch_id == branch.id,
            DoctorBranch.organisation_id == actor.organisation_id,
            DoctorBranch.is_active.is_(True),
        )
    )
    if doctor is None:
        raise _invalid("This doctor does not work at this branch.", field, "doctor_not_at_branch")
    return doctor


def _branch_department(db: Session, actor: Actor, branch: Branch, department_id: int) -> bool:
    return (
        db.scalar(
            select(Department.id).where(
                Department.id == department_id,
                Department.organisation_id == actor.organisation_id,
                Department.branch_id == branch.id,
                Department.is_active.is_(True),
            )
        )
        is not None
    )


def plan_visit(db: Session, actor: Actor, branch: Branch, body: VisitIn, *, prefix: str = "") -> VisitPlan:
    """Check the visit's doctor, department and visit type at ``branch`` before anything is written."""
    if body.doctor_id is None:
        raise _required(f"{prefix}doctor_id", "Doctor")
    doctor = doctor_at_branch(db, actor, branch, body.doctor_id, f"{prefix}doctor_id")
    if body.department_id is not None:
        if not _branch_department(db, actor, branch, body.department_id):
            raise _invalid("Choose a department of this branch.", f"{prefix}department_id")
        department_id: int | None = body.department_id
    elif doctor.department_id is not None and _branch_department(db, actor, branch, doctor.department_id):
        department_id = doctor.department_id
    else:
        department_id = None
    if body.appointment_type_id is not None:
        if not _active_master(db, actor, AppointmentType, body.appointment_type_id):
            raise _invalid("Choose a visit type from the list.", f"{prefix}appointment_type_id")
        type_id: int | None = body.appointment_type_id
    else:
        type_id = db.scalar(
            select(AppointmentType.id).where(
                AppointmentType.organisation_id == actor.organisation_id,
                AppointmentType.system_code == CONSULTATION,
                AppointmentType.is_active.is_(True),
            )
        )
    return VisitPlan(doctor, department_id, type_id)


def _local(at: datetime, zone: str) -> datetime:
    moment = at if at.tzinfo is not None else at.replace(tzinfo=UTC)
    return moment.astimezone(ZoneInfo(zone))


def _local_day(at: datetime, zone: str) -> date:
    return _local(at, zone).date()


def charges_for(
    db: Session, actor: Actor, branch: Branch, patient_id: int | None, doctor: Doctor, now: datetime
) -> rules.Charges:
    """The charges due for a visit of the patient with ``doctor`` now (``rules.charges_due``, the one
    authority for the preview and the visit). The patient's earlier visits with that doctor are read
    across the organisation's branches: the patient is already visible to the actor, and only the
    derived amounts leave the server. For a visit the caller holds the patient's row lock
    (``open_visit``), so two visits racing each other are charged one after the other (Verify R1)."""
    earlier: list[rules.EarlierVisit] = []
    if patient_id is not None:
        rows = db.execute(
            select(Visit.visited_at, Visit.consultation_fee_due, Visit.registration_fee_due).where(
                Visit.organisation_id == actor.organisation_id,
                Visit.patient_id == patient_id,
                Visit.doctor_id == doctor.id,
                Visit.is_active.is_(True),
            )
        ).all()
        earlier = [rules.EarlierVisit(_local_day(at, branch.time_zone), c, r) for at, c, r in rows]
    fees = rules.DoctorFees(
        consultation_fee=doctor.consultation_fee,
        free_consultation_days=doctor.free_consultation_days,
        registration_fee=doctor.registration_fee,
        registration_validity_days=doctor.registration_validity_days,
    )
    return rules.charges_due(fees, earlier, _local_day(now, branch.time_zone))


def _write_visit(db: Session, actor: Actor, branch: Branch, patient: Patient, plan: VisitPlan) -> Visit:
    now = datetime.now(UTC)
    charges = charges_for(db, actor, branch, patient.id, plan.doctor, now)
    number = next_number(
        db, organisation_id=actor.organisation_id, branch_id=branch.id, key=VISIT_SERIES, at=now
    )
    taken = numbering.SERIES[VISIT_SERIES].label
    conflict = _number_in_use(taken, "visit_number_in_use")
    if db.scalar(select(Visit.id).where(Visit.branch_id == branch.id, Visit.visit_number == number)):
        raise conflict
    visit = Visit(
        organisation_id=actor.organisation_id,
        branch_id=branch.id,
        patient_id=patient.id,
        visit_number=number,
        visited_at=now,
        doctor_id=plan.doctor.id,
        department_id=plan.department_id,
        appointment_type_id=plan.appointment_type_id,
        consultation_fee_due=charges.consultation_fee_due,
        consultation_fee_note=charges.consultation_fee_note,
        registration_fee_due=charges.registration_fee_due,
        registration_fee_note=charges.registration_fee_note,
    )
    db.add(visit)
    _flush(db, conflict)
    return visit


def visit_out(visit: Visit) -> dict[str, Any]:
    return {
        "id": visit.id,
        "visit_number": visit.visit_number,
        "visited_at": visit.visited_at,
        "patient_id": visit.patient_id,
        "branch_id": visit.branch_id,
        "doctor_id": visit.doctor_id,
        "department_id": visit.department_id,
        "appointment_type_id": visit.appointment_type_id,
        "consultation_fee_due": str(visit.consultation_fee_due),
        "consultation_fee_note": visit.consultation_fee_note,
        "registration_fee_due": str(visit.registration_fee_due),
        "registration_fee_note": visit.registration_fee_note,
        "version": visit.version,
    }


def check_open(patient: Patient) -> None:
    """A patient closed as a duplicate or inactive cannot be given a visit or an appointment."""
    if patient.closed_into_id is not None:
        raise Conflict("This patient was closed as a duplicate.", code="patient_closed")
    if not patient.is_active:
        raise Conflict("This patient is inactive.", code="patient_inactive")


def open_visit(db: Session, actor: Actor, patient_id: int, body: VisitIn) -> dict[str, Any]:
    """Open a visit for an existing patient at the active branch; 201 ``{visit, slip}``."""
    branch = active_clinic_branch(db, actor)
    # Locked and read afresh before it is checked and charged: a close, or another visit with the
    # same doctor, racing this one waits for it, and this one waits for them (Verify R1).
    patient = lock_patients(db, actor, {patient_id}).get(patient_id)
    if patient is None:
        raise NotFound("Record not found.")
    check_open(patient)
    plan = plan_visit(db, actor, branch, body)
    with db.begin_nested():
        visit = _write_visit(db, actor, branch, patient, plan)
    return {"visit": visit_out(visit), "slip": _slip(db, actor, visit, patient)}


def charges_preview(db: Session, actor: Actor, body: ChargesIn) -> dict[str, Any]:
    """The charges a visit would carry now, before saving (the screen never computes them)."""
    branch = active_clinic_branch(db, actor)
    patient = get_visible(db, actor, body.patient_id) if body.patient_id is not None else None
    if body.doctor_id is None:
        raise _required("doctor_id", "Doctor")
    doctor = doctor_at_branch(db, actor, branch, body.doctor_id, "doctor_id")
    charges = charges_for(db, actor, branch, patient.id if patient else None, doctor, datetime.now(UTC))
    return {
        "doctor_id": doctor.id,
        "patient_id": patient.id if patient else None,
        "consultation_fee_due": str(charges.consultation_fee_due),
        "consultation_fee_note": charges.consultation_fee_note,
        "registration_fee_due": str(charges.registration_fee_due),
        "registration_fee_note": charges.registration_fee_note,
    }


# --- Registration (PRD req. 2, 4, 5, 7; AC-REG-01 to AC-REG-03) -----------------------------------


def prepare_patient(
    db: Session, actor: Actor, branch: Branch, given: dict[str, Any]
) -> tuple[dict[str, Any], date]:
    """The column values of a new patient's fields (cleaned, required fields named) and the branch's
    date. Nothing is locked or written yet (also used by appointments, F-08)."""
    today = branch_today(db, actor.organisation_id, branch.id)
    values = _clean(db, actor, given, today)
    _check_required(values)
    return values, today


def insert_patient(
    db: Session, actor: Actor, branch: Branch, values: dict[str, Any], today: date, *, confirm_new: bool
) -> Patient:
    """Save a prepared patient: the mobile lock, the duplicate check (409 ``possible_duplicates``
    until ``confirm_new``), the patient number and the despite-duplicate event. Runs inside the
    caller's savepoint, so a refusal of the caller's later steps gives the number back (inv#17)."""
    lock_mobile(db, actor.organisation_id, values["mobile"])
    candidates = find_possible_duplicates(
        db, actor, mobile=values["mobile"], full_name=values["full_name"],
        date_of_birth=values["date_of_birth"], dob_is_estimated=values["dob_is_estimated"],
    )  # fmt: skip
    if candidates and not confirm_new:
        raise _possible_duplicates(candidates)
    number = next_number(db, organisation_id=actor.organisation_id, branch_id=branch.id, key=PATIENT_SERIES)
    conflict = _number_in_use(numbering.SERIES[PATIENT_SERIES].label, "patient_number_in_use")
    taken = db.scalar(
        select(Patient.id).where(
            Patient.organisation_id == actor.organisation_id, Patient.patient_number == number
        )
    )
    if taken is not None:
        raise conflict
    patient = Patient(
        organisation_id=actor.organisation_id,
        branch_id=branch.id,
        patient_number=number,
        first_visit_date=today,
        **values,
    )
    db.add(patient)
    _flush(db, conflict)
    if candidates:
        record_event(
            db,
            DUPLICATE_SAVED,
            organisation_id=actor.organisation_id,
            user_id=actor.user_id,
            branch_id=branch.id,
            table_name="patient",
            record_id=patient.id,
            ip_address=actor.ip_address,
            after={"candidate_patient_ids": [c["id"] for c in candidates]},
        )
    return patient


def register(db: Session, actor: Actor, body: RegisterIn) -> dict[str, Any]:
    """Register a patient and open the visit in one step; 201 ``{patient, visit, slip}``. Every
    check runs before a number is taken; a refused save takes no number (inv#17)."""
    branch = active_clinic_branch(db, actor)
    values, today = prepare_patient(db, actor, branch, body.model_dump(exclude={"visit", "confirm_new"}))
    plan = plan_visit(db, actor, branch, body.visit, prefix="visit.")
    with db.begin_nested():
        patient = insert_patient(db, actor, branch, values, today, confirm_new=body.confirm_new)
        visit = _write_visit(db, actor, branch, patient, plan)
    return {
        "patient": details(db, actor, patient.id),
        "visit": visit_out(visit),
        "slip": _slip(db, actor, visit, patient),
    }


# --- Edit (PRD req. 6; AC-REG-04) ----------------------------------------------------------------


def edit(db: Session, actor: Actor, patient_id: int, body: PatientEditIn) -> dict[str, Any]:
    """Change the fields sent, from the copy of ``version`` (inv#11); the audit hook keeps the
    before and after values (inv#6). A closed duplicate cannot be edited."""
    patient = get_visible(db, actor, patient_id)
    if patient.closed_into_id is not None:
        raise Conflict("This patient was closed as a duplicate.", code="patient_closed")
    check_version(patient, body.version)
    given = {f: getattr(body, f) for f in body.model_fields_set - {"version", "confirm_new"}}
    values = _clean(db, actor, given, branch_today(db, actor.organisation_id, patient.branch_id))
    _check_required({**{f: getattr(patient, f) for f, _ in REQUIRED}, **values})
    mobile = values.get("mobile")
    if "mobile" in values and mobile != patient.mobile:
        lock_mobile(db, actor.organisation_id, mobile)
        candidates = find_possible_duplicates(
            db, actor, mobile=mobile, full_name=None, date_of_birth=None, dob_is_estimated=False,
            exclude_id=patient.id,
        )  # fmt: skip
        if candidates and not body.confirm_new:
            raise _possible_duplicates(candidates)
    with db.begin_nested():
        for field, value in values.items():
            setattr(patient, field, value)
        db.flush()
    return details(db, actor, patient.id)


# --- OP slip (PRD req. 8) --------------------------------------------------------------------------


def _slip(db: Session, actor: Actor, visit: Visit, patient: Patient) -> dict[str, Any]:
    zone = db.scalar(select(Branch.time_zone).where(Branch.id == visit.branch_id)) or "UTC"
    today = _local_day(datetime.now(UTC), zone)
    header = print_header(db, organisation_id=actor.organisation_id, branch_id=visit.branch_id)

    def name_of(model: Any, value: int | None) -> str | None:
        return _names(db, model, [value]).get(value) if value is not None else None

    return {
        "header": asdict(header),
        "paper_size": paper_size(db, actor.organisation_id, SLIP_PRINT),
        "visit_id": visit.id,
        "patient_id": patient.id,
        "patient_number": patient.patient_number,
        "title": patient.title,
        "full_name": patient.full_name,
        "age": rules.age_on(patient.date_of_birth, today),
        "gender": name_of(Gender, patient.gender_id),
        "mobile": patient.mobile,
        "visit_number": visit.visit_number,
        "visited_at": visit.visited_at,
        # The branch's wall clock, so the printed date and time belong together whatever the
        # browser's zone (Verify R7).
        "visit_date": _local_day(visit.visited_at, zone),
        "visit_time": _local(visit.visited_at, zone).strftime("%H:%M"),
        "doctor": name_of(Doctor, visit.doctor_id),
        "department": name_of(Department, visit.department_id),
        "visit_type": name_of(AppointmentType, visit.appointment_type_id),
        "registration_fee_due": str(visit.registration_fee_due),
        "registration_fee_note": visit.registration_fee_note,
        "consultation_fee_due": str(visit.consultation_fee_due),
        "consultation_fee_note": visit.consultation_fee_note,
    }


def slip(db: Session, actor: Actor, visit_id: int) -> dict[str, Any]:
    """The OP slip data of a visit the actor can see (a clinic branch's, of a visible patient)."""
    visit = db.scalar(
        scoped(select(Visit), Visit, actor)
        .join(Branch, Branch.id == Visit.branch_id)
        .where(Visit.id == visit_id, Branch.kind == CLINIC)
    )
    if visit is None:
        raise NotFound("Record not found.")
    patient = db.scalar(clinic_patients(actor).where(Patient.id == visit.patient_id))
    if patient is None:
        raise NotFound("Record not found.")
    return _slip(db, actor, visit, patient)


# --- Closing a duplicate and reopening it (F-06-T3; PRD #44 req. 10; REQ-REG-009) -----------------
#
# Nothing is deleted or moved (inv#5): visits, documents and the ledger stay on the closed record,
# which stays readable by id and leaves search, duplicate candidates and the default list (the
# queries above keep ``closed_into_id IS NULL``). Both rows are locked before the checks, so two
# closes racing each other cannot form a chain of closed records.

CLOSE_SWITCH = "registration.close_duplicates"
CLOSED_EVENT = "patient_closed_as_duplicate"
REOPENED_EVENT = "patient_reopened"


def close_duplicates_on(db: Session, organisation_id: int) -> bool:
    """The Settings switch (the current application has no such action)."""
    return bool(get_setting(CLOSE_SWITCH, organisation_id=organisation_id, db=db))


def lock_patients(db: Session, actor: Actor, ids: set[int]) -> dict[int, Patient]:
    """Visible clinic patients by id, read afresh and locked for this transaction in id order."""
    rows = db.scalars(
        clinic_patients(actor)
        .where(Patient.id.in_(ids))
        .order_by(Patient.id)
        .with_for_update(of=Patient)
        .execution_options(populate_existing=True)
    ).all()
    return {p.id: p for p in rows}


def _event(db: Session, actor: Actor, action: str, patient: Patient, after: dict[str, Any]) -> None:
    """The close or reopen event: ids only, never a name or the reason's text."""
    record_event(
        db,
        action,
        organisation_id=actor.organisation_id,
        user_id=actor.user_id,
        branch_id=patient.branch_id,
        table_name="patient",
        record_id=patient.id,
        ip_address=actor.ip_address,
        after=after,
    )


def close(db: Session, actor: Actor, patient_id: int, body: CloseIn) -> dict[str, Any]:
    """Close the patient as a duplicate of ``kept_patient_id`` (409 when the switch is off, the
    record is already closed or has records closed into it, or the kept patient is the same record,
    closed, inactive or not found among the actor's clinic patients). A patient the actor cannot see
    answers 404 whatever the switch: visibility is checked first (Verify R4)."""
    kept_id = body.kept_patient_id
    rows = lock_patients(db, actor, {patient_id} if kept_id is None else {patient_id, kept_id})
    patient = rows.get(patient_id)
    if patient is None:
        raise NotFound("Record not found.")
    if not close_duplicates_on(db, actor.organisation_id):
        raise Conflict(
            "Closing duplicate patients is switched off in Settings.", code="close_duplicates_disabled"
        )
    if patient.closed_into_id is not None:
        raise Conflict("This patient was closed as a duplicate.", code="patient_closed")
    check_version(patient, body.version)
    if kept_id is None:
        raise _required("kept_patient_id", "The patient to keep")
    reason = (body.reason or "").strip()
    if not reason:
        raise _required("reason", "Reason")
    if kept_id == patient.id:
        raise Conflict("A patient cannot be closed into itself.", code="same_patient")
    kept = rows.get(kept_id)
    if kept is None:
        raise Conflict("The patient to keep was not found.", code="kept_patient_not_found")
    if kept.closed_into_id is not None:
        raise Conflict(
            "The patient to keep was itself closed as a duplicate. Choose the patient it was closed into.",
            code="kept_patient_closed",
        )
    if not kept.is_active:
        raise Conflict("The patient to keep is inactive.", code="kept_patient_inactive")
    has_duplicates = db.scalar(
        select(Patient.id)
        .where(Patient.organisation_id == actor.organisation_id, Patient.closed_into_id == patient.id)
        .limit(1)
    )
    if has_duplicates is not None:
        raise Conflict(
            "Other records were closed into this patient. Reopen them, or close them into the patient "
            "to keep, first.",
            code="patient_has_duplicates",
        )
    with db.begin_nested():
        patient.closed_into_id = kept.id
        patient.closed_at = datetime.now(UTC)
        patient.closed_by = actor.user_id
        patient.closed_reason = reason
        db.flush()
        _event(db, actor, CLOSED_EVENT, patient, {"kept_patient_id": kept.id})
    return details(db, actor, patient.id)


def reopen(db: Session, actor: Actor, patient_id: int, body: ReopenIn) -> dict[str, Any]:
    """Reverse a close: the four close columns are cleared. Allowed when the switch is off, so a
    record closed earlier can always be reversed."""
    patient = lock_patients(db, actor, {patient_id}).get(patient_id)
    if patient is None:
        raise NotFound("Record not found.")
    if patient.closed_into_id is None:
        raise Conflict("This patient is not closed as a duplicate.", code="patient_not_closed")
    check_version(patient, body.version)
    kept_id = patient.closed_into_id
    with db.begin_nested():
        patient.closed_into_id = None
        patient.closed_at = None
        patient.closed_by = None
        patient.closed_reason = None
        db.flush()
        _event(db, actor, REOPENED_EVENT, patient, {"closed_into_id": kept_id})
    return details(db, actor, patient.id)
