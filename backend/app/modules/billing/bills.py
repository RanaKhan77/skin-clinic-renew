"""Consultation and procedure bills, their preview and the bill reads (F-11-T2; task #97; Master PRD
F-11-T02; PRD #95 req. 1 to 3, 5 to 9; REQ-BIL-001, REQ-BIL-008; BR-BIL-043 to 045, 047, 063 to 067; D-19,
D-28, D-33; AC-BIL-01; tech spec #95 §Architecture; Open architecture decisions 2, 3, 5, 6, 7, 12).

- *Consultation bill*: at the actor's active clinic branch, for a visit of that branch, its patient locked
  and open. A visit holds one consultation bill that is not cancelled: a repeated or simultaneous create
  returns it (``created`` false, answered 200) and ``uq_bill_consultation_visit`` is the backstop. The
  registration fee and the consultation charge are **read from the visit's charges due**, never
  recomputed; reception may name a fee that is not due, billed at the doctor master's amount. Naming lines
  never drops a charge that is due: a visit has one consultation bill, so a dropped charge would be lost.
  The tax rate and SAC come from the fee settings (an empty tax rate: 0%).
- *Procedure bill*: each line's procedure active, at its rate in force on the bill date, with the tax rate
  and HSN/SAC of the master, entered exclusive or inclusive of GST, with at most one discount and its
  journey. IGST is never charged (bills are inside the state). A cess-type rate is taken as a second rate
  of a line only while ``billing.cess_on_new_bills`` is on.
- *Preview*: the same checks and the same line builder; it locks and writes nothing.
- Every amount comes from ``billing.rules``; rates, percentages, HSN/SAC and names are copied onto the
  line at save, so no later change alters a saved bill (inv#20). The number is taken after every check in
  the same savepoint as the rows, so a refused save leaves no gap (inv#17), and the patient ledger is
  posted in the same transaction. Lock order: the patient row, then the series counter; journeys are
  only read.
- Writes run in the caller's transaction; the route (``run_once``) commits. Write answers carry ids,
  numbers, statuses, amounts and ``version`` only, never a name or free text (the idempotency store keeps
  them; inv#21). Money leaves as decimal strings (inv#10).
"""

from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, fields
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, NotFound
from app.core.permissions import PERMISSIONS
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.modules.access.models import AppUser
from app.modules.appointments.models import Appointment
from app.modules.billing import access, ledger, rules
from app.modules.billing.models import (
    Bill,
    BillLine,
    BillVersion,
    Payment,
    PaymentAllocation,
    PaymentModeLine,
    Refund,
)
from app.modules.billing.schemas import (
    ConsultationBillIn,
    FeeLineIn,
    ProcedureBillIn,
    ProcedureLineIn,
)
from app.modules.journeys import access as journey_access
from app.modules.journeys import rules as journey_rules
from app.modules.journeys.models import TreatmentJourney
from app.modules.masters.models.billing import CorporateDiscount, TaxRate
from app.modules.masters.models.doctors import Doctor
from app.modules.masters.models.lists import BillCategory, PaymentMode
from app.modules.masters.models.treatments import ProcedureMaster
from app.modules.masters.service import active_options
from app.modules.masters.treatments import rate_on
from app.modules.org.models import Branch, Department
from app.modules.patients import service as patients
from app.modules.patients.models import Patient, Visit
from app.modules.settings.numbering import BILL_PREFIX, next_number
from app.modules.settings.service import get_setting

CONSULTATION = "consultation"
PROCEDURE = "procedure"
REGISTRATION = "registration"

# What the money columns hold (numeric(12,2)): the preview refuses what the save could not store.
MONEY_MAX = Decimal("9999999999.99")
ONE = Decimal(1)


@dataclass(frozen=True)
class Fee:
    """A fee of the consultation bill: its name on the line, the visit's charge due, the doctor master's
    amount and its two settings (decision 2)."""

    kind: str
    name: str
    due: str
    master: str
    tax_rate: str
    sac: str


# In print order (Master PRD §10.1.1).
FEES = (
    Fee(REGISTRATION, "Registration fee", "registration_fee_due", "registration_fee",
        "billing.registration_fee_tax_rate", "billing.registration_fee_sac"),
    Fee(CONSULTATION, "Consultation charge", "consultation_fee_due", "consultation_fee",
        "billing.consultation_fee_tax_rate", "billing.consultation_fee_sac"),
)  # fmt: skip


@dataclass(frozen=True)
class Built:
    """A line ready to save (no bill yet) and its amounts."""

    line: BillLine
    money: rules.LineAmounts


def _refuse(message: str, field: str | None, code: str = "invalid_value") -> AppError:
    return AppError(message, code=code, status_code=422, field=field)


def _required(label: str, field: str) -> AppError:
    return _refuse(f"{label} is required.", field, "required")


@contextmanager
def _line(index: int) -> Iterator[None]:
    """Name the line in the field of an error raised while it is built (``lines.0.journey_id``)."""
    try:
        yield
    except AppError as exc:
        exc.field = f"lines.{index}.{exc.field}" if exc.field else f"lines.{index}"
        raise


def rate_text(value: Decimal) -> str:
    """A percentage or a quantity as its three-place text (the columns' scale)."""
    return format(value.quantize(Decimal("0.001")), "f")


def _short(value: Decimal) -> str:
    """A percentage without trailing zeros, for a picker or a limit."""
    return format(value.normalize(), "f")


# --- The visit, its patient and the payment head -----------------------------------------------------


@dataclass(frozen=True)
class Desk:
    """Where and for whom a bill is made: the active branch, the visit, and the moment and the branch's
    date of the bill."""

    branch: Branch
    visit: Visit
    now: datetime
    on: date


def _desk(db: Session, actor: Actor, visit_id: int | None, *, lock: bool) -> Desk:
    """The checks every bill starts with: the active clinic branch, a visit of that branch (404) not in
    the future, and its patient open (409), locked and read afresh for a save."""
    branch = access.billing_branch(db, actor)
    if visit_id is None:
        raise _required("The visit", "visit_id")
    visit = db.scalar(
        access.patient_scoped(select(Visit), Visit, actor, branch_id=branch.id).where(
            Visit.id == visit_id, Visit.is_active.is_(True)
        )
    )
    if visit is None:
        raise NotFound("Record not found.")
    if lock:
        patient = patients.lock_patients(db, actor, {visit.patient_id}).get(visit.patient_id)
    else:
        patient = db.scalar(patients.clinic_patients(actor).where(Patient.id == visit.patient_id))
    if patient is None:
        raise NotFound("Record not found.")
    patients.check_open(patient)
    now = datetime.now(UTC)  # after the lock: the bill's date is the moment it is saved
    on = patients.branch_today(db, actor.organisation_id, branch.id, now=now)
    zone = ZoneInfo(patients.branch_zone(db, actor.organisation_id, branch.id))
    if visit.visited_at.astimezone(zone).date() > on:
        raise _refuse("This visit is in the future; it is billed on its day.", "visit_id")
    return Desk(branch, visit, now, on)


def _payment_head(db: Session, actor: Actor, branch_id: int, head_id: int | None) -> int | None:
    """The bill's payment head (decision 5): an active payment head of the branch, required while the
    setting is on."""
    if head_id is None:
        if get_setting("billing.payment_head_required", organisation_id=actor.organisation_id, db=db):
            raise _required("The payment head", "payment_head_id")
        return None
    found = db.scalar(
        scoped(select(Department.id), Department, actor, branch_id=branch_id).where(
            Department.id == head_id, Department.is_active.is_(True), Department.is_payment_head.is_(True)
        )
    )
    if found is None:
        raise _refuse("Choose a payment head from the list.", "payment_head_id")
    return found


# --- Lines: tax rates, journeys, discounts --------------------------------------------------------------


def _tax_rate(
    db: Session, actor: Actor, tax_rate_id: int | None, on: date, *, cess: bool = False
) -> TaxRate | None:
    """The organisation's tax rate, active and valid on ``on``, of the wanted type (GST or cess); None
    otherwise, never a default."""
    if tax_rate_id is None:
        return None
    return db.scalar(
        scoped(select(TaxRate), TaxRate, actor).where(
            TaxRate.id == tax_rate_id,
            TaxRate.is_active.is_(True),
            TaxRate.is_cess.is_(cess),
            or_(TaxRate.valid_from.is_(None), TaxRate.valid_from <= on),
            or_(TaxRate.valid_to.is_(None), TaxRate.valid_to >= on),
        )
    )


def _gst(rate: TaxRate | None, cess: TaxRate | None = None) -> rules.Tax:
    """The percentages copied onto the line. No IGST: a bill of F-11 is always inside the state. A cess
    rate's percentage is the sum of its two halves."""
    return rules.Tax(
        cgst_pct=rate.cgst_pct if rate is not None else Decimal(0),
        sgst_pct=rate.sgst_pct if rate is not None else Decimal(0),
        cess_pct=cess.cgst_pct + cess.sgst_pct if cess is not None else Decimal(0),
    )


def _journey(db: Session, actor: Actor, desk: Desk, journey_id: int) -> int:
    """An Active journey of the visit's patient at the bill's branch, whoever its treating doctor is
    (decision 6); 404 for another patient's or branch's, 409 when it is not Active."""
    journey = db.scalar(
        scoped(select(TreatmentJourney), TreatmentJourney, actor, branch_id=desk.branch.id).where(
            TreatmentJourney.id == journey_id,
            TreatmentJourney.patient_id == desk.visit.patient_id,
            TreatmentJourney.is_active.is_(True),
        )
    )
    if journey is None:
        raise NotFound("Record not found.", field="journey_id")
    if journey.status != journey_rules.ACTIVE:
        label = journey_rules.STATUS_LABELS.get(journey.status, journey.status)
        raise Conflict(
            f"This journey is {label.lower()}; only an Active journey can be billed.",
            code="journey_not_active",
            field="journey_id",
            details={"status": journey.status},
        )
    return journey.id


def _appointment_journey(db: Session, actor: Actor, desk: Desk) -> int | None:
    """The journey of the appointment the visit came from, while it is an Active journey of the patient
    at the branch; none otherwise (a default never refuses a bill)."""
    return db.scalar(
        scoped(select(TreatmentJourney.id), TreatmentJourney, actor, branch_id=desk.branch.id)
        .join(Appointment, Appointment.journey_id == TreatmentJourney.id)
        .where(
            Appointment.visit_id == desk.visit.id,
            Appointment.is_active.is_(True),
            Appointment.organisation_id == actor.organisation_id,
            TreatmentJourney.patient_id == desk.visit.patient_id,
            TreatmentJourney.is_active.is_(True),
            TreatmentJourney.status == journey_rules.ACTIVE,
        )
        .limit(1)
    )


def _journeys_on(db: Session, desk: Desk) -> bool:
    return journey_access.enabled(db, desk.branch.organisation_id, desk.branch.id)


def _no_journey(journey_id: int | None) -> None:
    """With journeys switched off no line carries one."""
    if journey_id is not None:
        raise Conflict(journey_access.DISABLED, code="journeys_disabled", field="journey_id")


@dataclass(frozen=True)
class Discount:
    pct: Decimal | None = None
    amount: Decimal | None = None
    corporate: CorporateDiscount | None = None


def _discount(db: Session, actor: Actor, line: ProcedureLineIn) -> Discount:
    """At most one of a percent, an amount or a corporate discount at its master percentage."""
    kinds = ("discount_pct", "discount_amount", "corporate_discount_id")
    given = [name for name in kinds if getattr(line, name) is not None]
    if len(given) > 1:
        raise _refuse("Give one discount on a line: a percent, an amount or a corporate discount.", given[-1])
    if line.corporate_discount_id is None:
        return Discount(pct=line.discount_pct, amount=line.discount_amount)
    corporate = db.scalar(
        scoped(select(CorporateDiscount), CorporateDiscount, actor).where(
            CorporateDiscount.id == line.corporate_discount_id, CorporateDiscount.is_active.is_(True)
        )
    )
    if corporate is None:
        raise _refuse("Choose a corporate discount from the list.", "corporate_discount_id")
    return Discount(pct=corporate.percent, corporate=corporate)


def _built(desk: Desk, number: int, tax: rules.Tax, money: rules.LineAmounts, **values: Any) -> Built:
    if max(money.gross, money.amount) > MONEY_MAX:
        raise _refuse("The amount of this line is too large.", "quantity", "out_of_range")
    line = BillLine(
        organisation_id=desk.branch.organisation_id,
        branch_id=desk.branch.id,
        line_no=number,
        **{f.name: getattr(tax, f.name) for f in fields(tax)},
        **{f.name: getattr(money, f.name) for f in fields(money)},
        **values,
    )
    return Built(line, money)


# --- The consultation bill's lines -----------------------------------------------------------------------


def fee_lines(db: Session, actor: Actor, desk: Desk, named: Sequence[FeeLineIn]) -> list[Built]:
    """The registration and consultation lines: every charge due on the visit, and a fee reception
    names that is not due, at the doctor master's amount."""
    wanted: dict[str, tuple[int, FeeLineIn]] = {}
    for index, line in enumerate(named):
        with _line(index):
            if line.item_kind is None:
                raise _required("The fee", "item_kind")
            if line.item_kind in wanted:
                raise _refuse("Each fee is billed once.", "item_kind")
            wanted[line.item_kind] = (index, line)
    billed = [fee for fee in FEES if getattr(desk.visit, fee.due) > 0 or fee.kind in wanted]
    if not billed:
        raise Conflict(
            "Nothing is due on this visit. Add the registration fee or the consultation charge to bill it.",
            code="no_charges_due",
        )
    journeys_on = _journeys_on(db, desk)
    default = _appointment_journey(db, actor, desk) if journeys_on else None
    built = []
    for number, fee in enumerate(billed, start=1):
        if fee.kind in wanted:
            index, line = wanted[fee.kind]
            with _line(index):
                built.append(_fee_line(db, actor, desk, fee, number, line, journeys_on, default))
        else:
            built.append(_fee_line(db, actor, desk, fee, number, None, journeys_on, default))
    return built


def _fee_line(
    db: Session,
    actor: Actor,
    desk: Desk,
    fee: Fee,
    number: int,
    line: FeeLineIn | None,
    journeys_on: bool,
    default_journey: int | None,
) -> Built:
    amount: Decimal = getattr(desk.visit, fee.due)
    if amount <= 0:
        doctor = db.scalar(scoped(select(Doctor), Doctor, actor).where(Doctor.id == desk.visit.doctor_id))
        master = getattr(doctor, fee.master) if doctor is not None else None
        if master is None or master <= 0:
            raise _refuse(
                f"The visit's doctor has no {fee.name.lower()} in the doctor master.",
                "item_kind",
                "rate_missing",
            )
        amount = master
    journey_id = default_journey
    if line is not None and "journey_id" in line.model_fields_set:
        journey_id = line.journey_id
        if not journeys_on:
            _no_journey(journey_id)
        elif journey_id is not None:
            journey_id = _journey(db, actor, desk, journey_id)
    tax_rate_id = get_setting(fee.tax_rate, organisation_id=actor.organisation_id, db=db)
    tax_rate = _tax_rate(db, actor, tax_rate_id, desk.on)
    if tax_rate_id is not None and tax_rate is None:
        raise _refuse(
            f"The tax rate set for the {fee.name.lower()} cannot be used on this date. "
            "Choose another one in Settings.",
            None,
            "fee_tax_rate_invalid",
        )
    tax = _gst(tax_rate)
    return _built(
        desk,
        number,
        tax,
        rules.line_amounts(amount, ONE, rules.EXCLUSIVE, tax),
        item_kind=fee.kind,
        doctor_id=desk.visit.doctor_id,
        item_name=fee.name,
        hsn_sac=get_setting(fee.sac, organisation_id=actor.organisation_id, db=db) or None,
        tax_rate_id=tax_rate.id if tax_rate is not None else None,
        entry_mode=rules.EXCLUSIVE,
        rate=amount,
        quantity=ONE,
        journey_id=journey_id,
    )


# --- The procedure bill's lines --------------------------------------------------------------------------


def procedure_lines(db: Session, actor: Actor, desk: Desk, lines: Sequence[ProcedureLineIn]) -> list[Built]:
    """The lines of a procedure bill dated ``desk.on``, each priced, taxed, discounted and tagged."""
    if not lines:
        raise _refuse("Add at least one procedure to the bill.", "lines", "required")
    if len(lines) > rules.MAX_LINES:
        raise _refuse(f"A bill holds at most {rules.MAX_LINES} lines.", "lines", "too_many")
    limit = access.discount_limit(db, actor)
    journeys_on = _journeys_on(db, desk)
    built = []
    for index, line in enumerate(lines):
        with _line(index):
            built.append(_procedure_line(db, actor, desk, index + 1, line, limit, journeys_on))
    return built


def _procedure_line(
    db: Session,
    actor: Actor,
    desk: Desk,
    number: int,
    line: ProcedureLineIn,
    limit: Decimal,
    journeys_on: bool,
) -> Built:
    item = "procedure_master_id"
    if line.procedure_master_id is None:
        raise _required("The procedure", item)
    procedure = db.scalar(
        scoped(select(ProcedureMaster), ProcedureMaster, actor).where(
            ProcedureMaster.id == line.procedure_master_id, ProcedureMaster.is_active.is_(True)
        )
    )
    if procedure is None:
        raise _refuse("Choose a procedure from the list.", item)
    rate = rate_on(db, procedure.id, desk.on)
    if rate is None:
        raise _refuse("This procedure has no rate on the bill date.", item, "rate_missing")
    tax_rate = _tax_rate(db, actor, procedure.tax_rate_id, desk.on)
    if tax_rate is None:
        raise _refuse(
            "This procedure has no tax rate that is valid on the bill date.", item, "tax_rate_missing"
        )
    hsn_sac = (procedure.hsn_sac or "").strip()
    if not hsn_sac:
        raise _refuse("This procedure has no HSN/SAC in the master.", item, "hsn_sac_missing")
    tax = _gst(tax_rate, _cess(db, actor, desk, line.cess_tax_rate_id))
    discount = _discount(db, actor, line)
    corporate = discount.corporate
    money = rules.line_amounts(
        rate.amount,
        line.quantity,
        line.entry_mode,
        tax,
        discount_pct=discount.pct,
        discount_amount=discount.amount,
    )
    rules.discount_check(
        money.gross, money.discount, limit, corporate.percent if corporate is not None else None
    )
    journey_id = None
    if not journeys_on:
        _no_journey(line.journey_id)
    elif line.journey_id is None:
        raise _refuse("Choose the patient's journey for this procedure.", "journey_id", "journey_required")
    else:
        journey_id = _journey(db, actor, desk, line.journey_id)
    return _built(
        desk,
        number,
        tax,
        money,
        item_kind=PROCEDURE,
        procedure_master_id=procedure.id,
        item_name=procedure.name,
        hsn_sac=hsn_sac,
        clinical_type=procedure.clinical_type,
        tax_rate_id=tax_rate.id,
        entry_mode=line.entry_mode,
        rate=rate.amount,
        quantity=line.quantity,
        discount_pct=discount.pct,
        corporate_discount_id=corporate.id if corporate is not None else None,
        corporate_discount_name=corporate.name if corporate is not None else None,
        comment=line.comment or None,
        journey_id=journey_id,
    )


def _cess(db: Session, actor: Actor, desk: Desk, tax_rate_id: int | None) -> TaxRate | None:
    """The line's second, cess-type rate (decision 12), only while new bills carry cess."""
    if tax_rate_id is None:
        return None
    if not get_setting("billing.cess_on_new_bills", organisation_id=actor.organisation_id, db=db):
        raise _refuse("New bills carry no cess.", "cess_tax_rate_id")
    rate = _tax_rate(db, actor, tax_rate_id, desk.on, cess=True)
    if rate is None:
        raise _refuse("Choose a cess rate from the list.", "cess_tax_rate_id")
    return rate


# --- Totals and the save ---------------------------------------------------------------------------------


def bill_totals(db: Session, actor: Actor, lines: Iterable[Built]) -> rules.BillTotals:
    """The bill's sums, rounded by ``billing.rounding``."""
    rule = str(get_setting("billing.rounding", organisation_id=actor.organisation_id, db=db))
    totals = rules.bill_totals([b.money for b in lines], rule)
    if max(totals.gross, totals.net, totals.total) > MONEY_MAX:
        raise _refuse("The total of this bill is too large.", "lines", "out_of_range")
    return totals


def _category(db: Session, actor: Actor, kind: str) -> BillCategory:
    """The locked bill category of ``kind`` (decision 3); every organisation holds it."""
    category = db.scalar(
        scoped(select(BillCategory), BillCategory, actor).where(
            BillCategory.system_code == kind, BillCategory.is_active.is_(True)
        )
    )
    if category is None:
        raise Conflict("The bill category of this bill is not set up.", code="bill_category_missing")
    return category


def _save(
    db: Session, actor: Actor, desk: Desk, kind: str, head_id: int | None, lines: Sequence[Built]
) -> Bill:
    """Number and store the bill with its lines and post it to the patient ledger, in one savepoint: an
    insert the schema refuses gives its number back."""
    category = _category(db, actor, kind)
    totals = bill_totals(db, actor, lines)
    status = rules.status_of(totals.total, rules.ZERO, rules.ZERO, False)
    settled = status == rules.PAID  # nothing to pay
    with db.begin_nested():
        bill = Bill(
            organisation_id=actor.organisation_id,
            branch_id=desk.branch.id,
            patient_id=desk.visit.patient_id,
            visit_id=desk.visit.id,
            bill_category_id=category.id,
            kind=kind,
            bill_number=next_number(
                db,
                organisation_id=actor.organisation_id,
                branch_id=desk.branch.id,
                key=f"{BILL_PREFIX}{category.code}",
                at=desk.now,
            ),
            bill_date=desk.on,
            billed_at=desk.now,
            doctor_id=desk.visit.doctor_id,
            department_id=desk.visit.department_id,
            payment_head_id=head_id,
            allocated_amount=rules.ZERO,
            refunded_amount=rules.ZERO,
            status=status,
            settled_by=actor.user_id if settled else None,
            settled_at=desk.now if settled else None,
            origin=rules.CLINIC,
            **{f.name: getattr(totals, f.name) for f in fields(totals)},
        )
        db.add(bill)
        db.flush()
        for built in lines:
            built.line.bill_id = bill.id
            db.add(built.line)
        db.flush()
        ledger.post(
            db,
            actor,
            "bill",
            patient_id=bill.patient_id,
            branch_id=bill.branch_id,
            entry_date=bill.bill_date,
            amount=bill.total,
            bill_id=bill.id,
        )
    return bill


def consultation_bill_of(db: Session, organisation_id: int, visit_id: int) -> Bill | None:
    """The visit's consultation bill that is not cancelled, if any."""
    return db.scalar(
        select(Bill).where(
            Bill.organisation_id == organisation_id,
            Bill.visit_id == visit_id,
            Bill.kind == CONSULTATION,
            Bill.status != rules.CANCELLED,
            Bill.is_active.is_(True),
        )
    )


def create_consultation(db: Session, actor: Actor, body: ConsultationBillIn) -> dict[str, Any]:
    """The visit's consultation bill: made (``created`` true, 201) or the one it already has (200)."""
    desk = _desk(db, actor, body.visit_id, lock=True)
    existing = consultation_bill_of(db, actor.organisation_id, desk.visit.id)
    if existing is not None:
        return bill_out(existing, created=False)
    lines = fee_lines(db, actor, desk, body.lines or [])
    head_id = _payment_head(db, actor, desk.branch.id, body.payment_head_id)
    try:
        bill = _save(db, actor, desk, CONSULTATION, head_id, lines)
    except IntegrityError:  # a create that slipped past the check meets uq_bill_consultation_visit
        existing = consultation_bill_of(db, actor.organisation_id, desk.visit.id)
        if existing is None:
            raise
        return bill_out(existing, created=False)
    return bill_out(bill, created=True)


def create_procedure(db: Session, actor: Actor, body: ProcedureBillIn) -> dict[str, Any]:
    """A procedure bill of the visit; a visit may have several."""
    desk = _desk(db, actor, body.visit_id, lock=True)
    lines = procedure_lines(db, actor, desk, body.lines)
    head_id = _payment_head(db, actor, desk.branch.id, body.payment_head_id)
    return bill_out(_save(db, actor, desk, PROCEDURE, head_id, lines), created=True)


def preview(db: Session, actor: Actor, body: ProcedureBillIn) -> dict[str, Any]:
    """The lines and totals a procedure bill would get now; nothing is locked or written. The payment
    head is not asked for: the totals do not depend on it."""
    desk = _desk(db, actor, body.visit_id, lock=False)
    lines = procedure_lines(db, actor, desk, body.lines)
    return preview_out(db, actor, desk, lines)


def preview_out(db: Session, actor: Actor, desk: Desk, lines: Sequence[Built]) -> dict[str, Any]:
    """The built lines and their totals at the desk's date, as both previews answer them (a new bill's, and
    an edit's in ``changes.py``)."""
    totals = bill_totals(db, actor, lines)
    return {
        "bill_date": desk.on,
        **_amounts(totals),
        "total_in_words": rules.amount_in_words(totals.total),
        "lines": [line_out(b.line) for b in lines],
    }


# --- Answers ----------------------------------------------------------------------------------------------


def _amounts(source: Any) -> dict[str, str | None]:
    """The ten stored amounts of a bill (or of its totals) as decimal strings."""
    return {f.name: rules.money_text(getattr(source, f.name)) for f in fields(rules.BillTotals)}


def received_of(bill: Bill) -> Decimal:
    return bill.allocated_amount - bill.refunded_amount


def balance_of(bill: Bill) -> Decimal:
    """What is still to pay; a cancelled bill owes nothing."""
    return rules.ZERO if bill.status == rules.CANCELLED else bill.total - received_of(bill)


def bill_out(bill: Bill, *, created: bool) -> dict[str, Any]:
    """A bill in a write answer: ids, number, date, status, amounts and ``version`` only (inv#21)."""
    return {
        "id": bill.id,
        "bill_number": bill.bill_number,
        "kind": bill.kind,
        "bill_date": bill.bill_date,
        "visit_id": bill.visit_id,
        "patient_id": bill.patient_id,
        "status": bill.status,
        **_amounts(bill),
        "balance": rules.money_text(balance_of(bill)),
        "version": bill.version,
        "created": created,
    }


def line_out(line: BillLine) -> dict[str, Any]:
    """A line as stored, or as the preview built it (the same shape, so the two compare)."""
    return {
        "line_no": line.line_no,
        "item_kind": line.item_kind,
        "procedure_master_id": line.procedure_master_id,
        "doctor_id": line.doctor_id,
        "item_name": line.item_name,
        "hsn_sac": line.hsn_sac,
        "clinical_type": line.clinical_type,
        "tax_rate_id": line.tax_rate_id,
        **{f.name: rate_text(getattr(line, f.name)) for f in fields(rules.Tax)},
        "entry_mode": line.entry_mode,
        "rate": rules.money_text(line.rate),
        "quantity": rate_text(line.quantity),
        "discount_pct": rate_text(line.discount_pct) if line.discount_pct is not None else None,
        "corporate_discount_id": line.corporate_discount_id,
        "corporate_discount_name": line.corporate_discount_name,
        **{f.name: rules.money_text(getattr(line, f.name)) for f in fields(rules.LineAmounts)},
        "comment": line.comment,
        "journey_id": line.journey_id,
    }


# --- Reads: options and the visits to bill -----------------------------------------------------------------


def _picker(rows: Iterable[Any], *more: str) -> list[dict[str, Any]]:
    return [{"id": r.id, "name": r.name, **{m: getattr(r, m) for m in more}} for r in rows]


def options(db: Session, actor: Actor) -> dict[str, Any]:
    """What the billing screens offer at the active branch, and what the user may do."""
    branch = access.billing_branch(db, actor)
    org = actor.organisation_id
    heads = db.scalars(
        scoped(select(Department), Department, actor, branch_id=branch.id)
        .where(Department.is_active.is_(True), Department.is_payment_head.is_(True))
        .order_by(Department.name, Department.id)
    ).all()
    corporate = active_options(db, actor, "corporate-discounts")
    # Offered only while new bills carry cess (the master's own rule).
    cess = [r for r in active_options(db, actor, "tax-rates") if r.is_cess]
    modes = active_options(db, actor, "payment-modes")
    return {
        "branch_id": branch.id,
        "today": patients.branch_today(db, org, branch.id),
        "bill_categories": _picker(active_options(db, actor, "bill-categories"), "code"),
        "payment_modes": _picker(modes, "needs_reference", "system_code"),
        "corporate_discounts": [
            {"id": r.id, "name": r.name, "percent": _short(r.percent)} for r in corporate
        ],
        "payment_heads": _picker(heads),
        "expense_heads": _picker(active_options(db, actor, "expense-heads")),
        "procedures": _picker(active_options(db, actor, "treatments"), "code", "clinical_type"),
        "cess_rates": [
            {"id": r.id, "name": r.name, "percent": _short(r.cgst_pct + r.sgst_pct)} for r in cess
        ],
        "discount_limit": _short(access.discount_limit(db, actor)),
        "payment_head_required": bool(
            get_setting("billing.payment_head_required", organisation_id=org, db=db)
        ),
        "opening_cash_entry": bool(get_setting("billing.opening_cash_entry", organisation_id=org, db=db)),
        "journeys_enabled": journey_access.enabled(db, org, branch.id),
        "can": {code: actor.can(code) for code in PERMISSIONS if code.startswith("billing.")},
    }


def _day_bounds(day: date, zone: str) -> tuple[datetime, datetime]:
    tz = ZoneInfo(zone)
    return (
        datetime.combine(day, time.min, tz).astimezone(UTC),
        datetime.combine(day + timedelta(days=1), time.min, tz).astimezone(UTC),
    )


def _count(db: Session, query: Any) -> int:
    return int(db.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0)


def _patient(patient: Patient) -> dict[str, Any]:
    return {"id": patient.id, "patient_number": patient.patient_number, "full_name": patient.full_name}


def visits_to_bill(
    db: Session, actor: Actor, *, day: date | None = None, q: str = "", page: int = 1
) -> dict[str, Any]:
    """The visits of a day (today by default) at the active branch with their charges due and their bills.
    ``to_bill`` marks a visit with charges due and no consultation bill; a free revisit is listed too, for
    a procedure bill or a named fee. ``q`` matches the patient number or the OP number only: a name or a
    mobile never belongs in a URL (inv#21)."""
    branch = access.billing_branch(db, actor)
    on = day or patients.branch_today(db, actor.organisation_id, branch.id)
    start, end = _day_bounds(on, patients.branch_zone(db, actor.organisation_id, branch.id))
    query = (
        access.patient_scoped(select(Visit, Patient, Doctor.name), Visit, actor, branch_id=branch.id)
        .join(Patient, Patient.id == Visit.patient_id)
        .join(Doctor, Doctor.id == Visit.doctor_id)
        .where(Visit.is_active.is_(True), Visit.visited_at >= start, Visit.visited_at < end)
    )
    text = q.strip()
    if text:
        query = query.where(
            or_(
                Patient.patient_number.icontains(text, autoescape=True),
                Visit.visit_number.icontains(text, autoescape=True),
            )
        )
    total = _count(db, query.with_only_columns(Visit.id))
    size = patients.page_size(db, actor)
    rows = db.execute(
        query.order_by(Visit.visited_at.desc(), Visit.id.desc()).offset((page - 1) * size).limit(size)
    ).all()
    made: dict[int, list[Bill]] = {}
    for bill in db.scalars(
        scoped(select(Bill), Bill, actor, branch_id=branch.id)
        .where(Bill.visit_id.in_([v.id for v, _, _ in rows]), Bill.is_active.is_(True))
        .order_by(Bill.id)
    ):
        made.setdefault(bill.visit_id or 0, []).append(bill)
    return {
        "date": on,
        "items": [_visit_row(v, p, doctor, made.get(v.id, [])) for v, p, doctor in rows],
        "total": total,
        "page": page,
        "page_size": size,
    }


def _visit_row(visit: Visit, patient: Patient, doctor: str, made: Sequence[Bill]) -> dict[str, Any]:
    billed = any(b.kind == CONSULTATION and b.status != rules.CANCELLED for b in made)
    due = visit.registration_fee_due + visit.consultation_fee_due
    return {
        "id": visit.id,
        "visit_number": visit.visit_number,
        "visited_at": visit.visited_at,
        "patient": _patient(patient),
        "doctor": {"id": visit.doctor_id, "name": doctor},
        "registration_fee_due": rules.money_text(visit.registration_fee_due),
        "consultation_fee_due": rules.money_text(visit.consultation_fee_due),
        "registration_fee_note": visit.registration_fee_note,
        "consultation_fee_note": visit.consultation_fee_note,
        "to_bill": due > 0 and not billed,
        "bills": [
            {
                "id": b.id,
                "bill_number": b.bill_number,
                "kind": b.kind,
                "status": b.status,
                "total": rules.money_text(b.total),
                "balance": rules.money_text(balance_of(b)),
            }
            for b in made
        ],
    }


# --- Reads: the bill list and one bill ---------------------------------------------------------------------


@dataclass(frozen=True)
class BillFilter:
    tab: str = "all"
    category: str | None = None
    status: str | None = None
    patient_id: int | None = None
    doctor_id: int | None = None
    from_date: date | None = None
    to_date: date | None = None


def list_bills(db: Session, actor: Actor, wanted: BillFilter, *, page: int = 1) -> dict[str, Any]:
    """The bills of the actor's branches, newest first; the ``today`` tab is the active branch's day."""
    query = (
        access.patient_scoped(
            select(Bill, Patient, BillCategory.name, Doctor.name, Visit.visit_number), Bill, actor
        )
        .join(Patient, Patient.id == Bill.patient_id)
        .join(BillCategory, BillCategory.id == Bill.bill_category_id)
        .outerjoin(Doctor, Doctor.id == Bill.doctor_id)
        .outerjoin(Visit, Visit.id == Bill.visit_id)
        .where(Bill.is_active.is_(True))
    )
    if wanted.tab == "today":
        branch = access.billing_branch(db, actor)
        today = patients.branch_today(db, actor.organisation_id, branch.id)
        query = query.where(Bill.branch_id == branch.id, Bill.bill_date == today)
    if wanted.category is not None:
        query = query.where(BillCategory.code == wanted.category)
    if wanted.status is not None:
        query = query.where(Bill.status == wanted.status)
    if wanted.patient_id is not None:
        query = query.where(Bill.patient_id == wanted.patient_id)
    if wanted.doctor_id is not None:
        query = query.where(Bill.doctor_id == wanted.doctor_id)
    if wanted.from_date is not None:
        query = query.where(Bill.bill_date >= wanted.from_date)
    if wanted.to_date is not None:
        query = query.where(Bill.bill_date <= wanted.to_date)
    total = _count(db, query.with_only_columns(Bill.id))
    size = patients.page_size(db, actor)
    rows = db.execute(
        query.order_by(Bill.bill_date.desc(), Bill.id.desc()).offset((page - 1) * size).limit(size)
    )
    items = [
        {
            "id": bill.id,
            "bill_number": bill.bill_number,
            "bill_date": bill.bill_date,
            "branch_id": bill.branch_id,
            "kind": bill.kind,
            "category": category,
            "patient": _patient(patient),
            "visit_id": bill.visit_id,
            "visit_number": visit_number,
            "doctor": doctor,
            "total": rules.money_text(bill.total),
            "received": rules.money_text(received_of(bill)),
            "balance": rules.money_text(balance_of(bill)),
            "status": bill.status,
            "version": bill.version,
        }
        for bill, patient, category, doctor, visit_number in rows
    ]
    return {"items": items, "total": total, "page": page, "page_size": size}


def _allowed(check: Callable[[], None]) -> bool:
    try:
        check()
    except AppError:
        return False
    return True


def _can(db: Session, actor: Actor, bill: Bill) -> dict[str, bool]:
    """What the user may do with the bill now, by the same rules the actions apply (a closed day is the
    action's own check)."""
    org = actor.organisation_id
    today = patients.branch_today(db, org, bill.branch_id)
    here = actor.active_branch_id == bill.branch_id and bill.status != rules.CANCELLED
    window = str(get_setting("billing.cancel_window", organisation_id=org, db=db))
    days = get_setting("billing.refund_limit_days", organisation_id=org, db=db)

    def refund() -> None:
        rules.refund_check(
            bill.allocated_amount, bill.refunded_amount, rules.PAISA, bill.bill_date, today, days
        )

    def cancel() -> None:
        rules.cancel_check(window, bill.bill_date, today, received_of(bill))

    def edit() -> None:
        rules.edit_check(bill.allocated_amount)

    clinic = bill.origin == rules.CLINIC  # a migrated bill is never recalculated (REQ-PRT-007)
    return {
        "print": actor.can("billing.print"),
        "edit": here and clinic and actor.can("billing.edit") and _allowed(edit),
        "cancel": here and actor.can("billing.cancel") and _allowed(cancel),
        "collect": here and actor.can("billing.collect") and balance_of(bill) > 0,
        "refund": here and actor.can("billing.refunds.approve") and _allowed(refund),
    }


def _allocations(db: Session, actor: Actor, bill_id: int) -> list[dict[str, Any]]:
    """The payments applied to the bill, each with its modes and their amounts (no reference)."""
    rows = db.execute(
        scoped(select(PaymentAllocation, Payment), PaymentAllocation, actor)
        .join(Payment, Payment.id == PaymentAllocation.payment_id)
        .where(PaymentAllocation.bill_id == bill_id, PaymentAllocation.is_active.is_(True))
        .order_by(PaymentAllocation.id)
    ).all()
    columns = select(PaymentModeLine.payment_id, PaymentMode.name, PaymentModeLine.amount)
    modes: dict[int, list[dict[str, Any]]] = {}
    for payment_id, name, amount in db.execute(
        scoped(columns, PaymentModeLine, actor)
        .join(PaymentMode, PaymentMode.id == PaymentModeLine.payment_mode_id)
        .where(PaymentModeLine.payment_id.in_([p.id for _, p in rows]), PaymentModeLine.is_active.is_(True))
        .order_by(PaymentModeLine.id)
    ):
        modes.setdefault(payment_id, []).append({"name": name, "amount": rules.money_text(amount)})
    return [
        {
            "id": a.id,
            "payment_id": p.id,
            "receipt_number": p.receipt_number,
            "paid_at": p.paid_at,
            "allocated_on": a.allocated_on,
            "amount": rules.money_text(a.amount),
            "modes": modes.get(p.id, []),
        }
        for a, p in rows
    ]


def bill_detail(db: Session, actor: Actor, bill_id: int) -> dict[str, Any]:
    """One bill of the actor's branches with its lines, payments applied, refunds, versions and what the
    user may do; 404 otherwise. Every amount is the stored one."""
    bill = db.scalar(
        access.patient_scoped(select(Bill), Bill, actor).where(Bill.id == bill_id, Bill.is_active.is_(True))
    )
    if bill is None:
        raise NotFound("Record not found.")

    def named(model: Any, row_id: int | None) -> dict[str, Any] | None:
        """The id and name of a row the bill itself refers to."""
        row = db.get(model, row_id) if row_id is not None else None
        return {"id": row.id, "name": row.name} if row is not None else None

    refunds = db.execute(
        scoped(select(Refund, PaymentMode.name), Refund, actor)
        .join(PaymentMode, PaymentMode.id == Refund.payment_mode_id)
        .where(Refund.bill_id == bill.id, Refund.is_active.is_(True))
        .order_by(Refund.id)
    ).all()
    versions = db.scalars(
        scoped(select(BillVersion), BillVersion, actor)
        .where(BillVersion.bill_id == bill.id)
        .order_by(BillVersion.number)
    ).all()
    lines = db.scalars(
        scoped(select(BillLine), BillLine, actor)
        .where(BillLine.bill_id == bill.id, BillLine.is_active.is_(True))
        .order_by(BillLine.line_no, BillLine.id)
    ).all()
    people = {bill.created_by, bill.edited_by, bill.cancelled_by, bill.settled_by}
    people |= {r.approved_by for r, _ in refunds} | {v.created_by for v in versions}
    names: dict[int | None, str] = {
        user_id: name
        for user_id, name in db.execute(
            select(AppUser.id, AppUser.full_name).where(
                AppUser.id.in_([p for p in people if p is not None]),
                AppUser.organisation_id == actor.organisation_id,
            )
        )
    }
    patient = db.get(Patient, bill.patient_id)
    visit = db.get(Visit, bill.visit_id) if bill.visit_id is not None else None
    return {
        "id": bill.id,
        "bill_number": bill.bill_number,
        "bill_date": bill.bill_date,
        "billed_at": bill.billed_at,
        "branch_id": bill.branch_id,
        "kind": bill.kind,
        "origin": bill.origin,
        "category": named(BillCategory, bill.bill_category_id),
        "patient": _patient(patient) if patient is not None else None,
        "visit": {"id": visit.id, "visit_number": visit.visit_number, "visited_at": visit.visited_at}
        if visit is not None
        else None,
        "doctor": named(Doctor, bill.doctor_id),
        "department": named(Department, bill.department_id),
        "payment_head": named(Department, bill.payment_head_id),
        **_amounts(bill),
        "total_in_words": rules.amount_in_words(bill.total),
        "received": rules.money_text(received_of(bill)),
        "balance": rules.money_text(balance_of(bill)),
        "status": bill.status,
        "billed_by": names.get(bill.created_by),
        "settled_by": names.get(bill.settled_by),
        "settled_at": bill.settled_at,
        "edit_count": bill.edit_count,
        "edited_by": names.get(bill.edited_by),
        "edited_at": bill.edited_at,
        "cancel_reason": bill.cancel_reason,
        "cancelled_by": names.get(bill.cancelled_by),
        "cancelled_at": bill.cancelled_at,
        "version": bill.version,
        "lines": [line_out(line) for line in lines],
        "allocations": _allocations(db, actor, bill.id),
        "refunds": [
            {
                "id": r.id,
                "refund_number": r.refund_number,
                "refunded_at": r.refunded_at,
                "amount": rules.money_text(r.amount),
                "mode": mode,
                "reason": r.reason,
                "approved_by": names.get(r.approved_by),
            }
            for r, mode in refunds
        ],
        "versions": [
            {
                "number": v.number,
                "reason": v.reason,
                "edited_at": v.created_at,
                "edited_by": names.get(v.created_by),
            }
            for v in versions
        ],
        "can": _can(db, actor, bill),
    }
