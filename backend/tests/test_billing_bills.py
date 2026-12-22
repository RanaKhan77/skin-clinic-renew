"""Consultation and procedure bills (F-11-T2; task #97; PRD #95 req. 1 to 3, 5 to 9; REQ-BIL-001, REQ-BIL-008;
BR-BIL-043 to 045, 047, 063 to 067; D-19, D-28, D-33; AC-BIL-01; tech spec #95 §Architecture, §Contracts
routes, §Testing T2; Open architecture decisions 2, 3, 5, 6, 7, 12).

AC1 the consultation bill from the charges due and the fee settings; AC2 one per visit and gapless numbers,
with two real sessions; AC3 the procedure bill's rates, tax, rounding and the preview; AC4 discounts,
journeys and the payment head; AC5 options, reads, audit and privacy; and the role discount limits written
once (decision 7). Every name, number and amount is invented (inv#8).
"""

import json
import logging
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.permissions import PERMISSIONS
from app.core.request_context import Actor
from app.devdata.synthetic import Synthetic
from app.models.base import Base
from app.modules.access.defaults import seed_roles, sync_permissions
from app.modules.access.models import AppUser
from app.modules.audit.models import AuditLog
from app.modules.audit.service import MASK
from app.modules.auth.models import IdempotencyRequest
from app.modules.billing import bills, rules
from app.modules.billing.models import Bill, BillLine, BillVersion
from app.modules.billing.schemas import ConsultationBillIn, ProcedureBillIn, ProcedureLineIn
from app.modules.journeys.models import TreatmentJourney
from app.modules.masters.models.billing import CorporateDiscount, TaxRate
from app.modules.masters.models.doctors import Doctor, DoctorBranch
from app.modules.masters.models.treatments import ProcedureMaster, ProcedureRate, TreatmentCategory
from app.modules.masters.system_values import ensure_system_values
from app.modules.org.models import Branch, Department, Organisation
from app.modules.patients.models import Patient, PatientLedger, Visit
from app.modules.settings.models import NumberSeries, NumberSeriesCounter, SettingValue
from app.modules.settings.numbering import financial_year_label
from app.modules.settings.service import Target, reset_setting
from app.modules.settings.service import set_setting as change_setting
from tests.appointments_support import appointment, close_patient, counters, error, ok, outside_branch
from tests.billing_factory import BillingScene, Line, make_bill, make_payment, make_refund, make_scene
from tests.conftest import PASSWORD, sign_in
from tests.journeys_support import own_session, race

D = Decimal
API = "/api/v1/billing"
BILLS = f"{API}/bills"
CONSULTATION = f"{BILLS}/consultation"
PROCEDURE = f"{BILLS}/procedure"
PREVIEW = f"{BILLS}/preview"
LIMIT = "procedures.discount_limit_percent"
SECRET = "Invented Quorvane remark 7719"  # free text: never in an error, a log or an audit row
MONEY = ("gross", "discount", "taxable", "cgst", "sgst", "igst", "cess", "net", "round_off", "total")
_SEEDS = iter(range(500, 600))  # one seed per invented user, so their mobiles differ


def key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


@dataclass
class B:
    """The billing scene with the routes: an administrator signed in, the procedure priced 1,500.00."""

    client: Any
    scene: BillingScene
    admin: dict[str, str]
    category: TreatmentCategory

    @property
    def db(self) -> Session:
        return self.scene.db

    @property
    def org(self) -> int:
        return self.scene.org

    def post(self, url: str, body: Any, headers: dict[str, str] | None = None, idem=None) -> Any:
        return self.client.post(url, json=body, headers={**(headers or self.admin), **(idem or key())})

    def get(self, url: str, headers: dict[str, str] | None = None, **params: Any) -> Any:
        return self.client.get(url, params=params, headers=headers or self.admin)

    def consultation(self, visit: Visit | None = None, headers=None, idem=None, **body: Any) -> Any:
        return self.post(
            CONSULTATION, {"visit_id": (visit or self.scene.visit).id, **body}, headers=headers, idem=idem
        )

    def line(self, **over: Any) -> dict[str, Any]:
        values = {"procedure_master_id": self.scene.procedure.id, **over}
        if "journey_id" not in values:
            values["journey_id"] = self.journey().id
        return values

    def procedure(self, *lines: dict[str, Any], headers=None, visit: Visit | None = None, **body: Any) -> Any:
        return self.post(
            PROCEDURE, {"visit_id": (visit or self.scene.visit).id, "lines": list(lines), **body}, headers
        )

    def preview(self, *lines: dict[str, Any], headers=None) -> Any:
        return self.client.post(
            PREVIEW,
            json={"visit_id": self.scene.visit.id, "lines": list(lines)},
            headers=headers or self.admin,
        )

    def detail(self, bill_id: int) -> dict[str, Any]:
        return ok(self.get(f"{BILLS}/{bill_id}"))

    def journey(self, who: Patient | None = None, *, status: str = "active", branch: Branch | None = None):
        """The first Active journey of the patient at the branch, made when missing; a new one for any
        other status."""
        person = who or self.scene.patient
        where = branch or self.scene.branch
        if status == "active":
            found = self.db.scalars(
                select(TreatmentJourney)
                .where(
                    TreatmentJourney.patient_id == person.id,
                    TreatmentJourney.status == "active",
                    TreatmentJourney.branch_id == where.id,
                )
                .order_by(TreatmentJourney.id)
            ).first()
            if found is not None:
                return found
        row = TreatmentJourney(
            organisation_id=self.org,
            branch_id=where.id,
            patient_id=person.id,
            treatment_category_id=self.category.id,
            treatment_id=self.scene.procedure.id,
            doctor_id=self.scene.doctor_id,
            start_date=self.scene.today(),
            status=status,
            origin="patient",
            closed_at=datetime.now(UTC) if status in ("completed", "discontinued") else None,
        )
        self.db.add(row)
        self.db.flush()
        return row

    def new_procedure(self, name: str, amount: str | None = "1000.00", **over: Any) -> ProcedureMaster:
        values: dict[str, Any] = {
            "organisation_id": self.org,
            "name": name,
            "clinical_type": "medical",
            "tax_rate_id": self.scene.tax.id,
            "hsn_sac": "999311",
        }
        values.update(over)
        row = ProcedureMaster(**values)
        self.db.add(row)
        self.db.flush()
        if amount is not None:
            self.rate(row, amount, self.scene.today())
        return row

    def rate(self, procedure: ProcedureMaster, amount: str, since: date) -> ProcedureRate:
        row = ProcedureRate(
            organisation_id=self.org, procedure_master_id=procedure.id, amount=D(amount), effective_from=since
        )
        self.db.add(row)
        self.db.flush()
        return row

    def tax(self, name: str, cgst: str, sgst: str, **over: Any) -> TaxRate:
        row = TaxRate(organisation_id=self.org, name=name, cgst_pct=D(cgst), sgst_pct=D(sgst), **over)
        self.db.add(row)
        self.db.flush()
        return row

    def corporate(self, name: str, percent: str, **over: Any) -> CorporateDiscount:
        row = CorporateDiscount(organisation_id=self.org, name=name, percent=D(percent), **over)
        self.db.add(row)
        self.db.flush()
        return row

    def user(self, *roles: str) -> dict[str, str]:
        """A signed-in user of the scene's branch holding the seeded ``roles``."""
        name = f"inv.{uuid.uuid4().hex[:10]}"
        Synthetic(self.db, seed=next(_SEEDS)).user(
            self.scene.world.organisation,
            name,
            PASSWORD,
            roles=[self.scene.world.roles[r] for r in roles],
            branches=[self.scene.branch],
        )
        return sign_in(self.client, name)

    def head(self, name: str = "Invented Skin Desk", **over: Any) -> Department:
        values: dict[str, Any] = {
            "organisation_id": self.org,
            "branch_id": self.scene.branch.id,
            "code": f"H{uuid.uuid4().hex[:6]}",
            "name": name,
            "is_payment_head": True,
        }
        values.update(over)
        row = Department(**values)
        self.db.add(row)
        self.db.flush()
        return row

    def count(self, model: Any) -> int:
        return int(self.db.scalar(select(func.count()).select_from(model)) or 0)


@pytest.fixture
def b(client, db, world) -> B:
    scene = make_scene(db, world)
    category = TreatmentCategory(organisation_id=scene.org, name="Invented Acne Care")
    db.add(category)
    db.flush()
    made = B(client, scene, sign_in(client, world.users["admin"].username), category)
    made.rate(scene.procedure, "1500.00", scene.today() - timedelta(days=30))
    return made


@pytest.fixture
def fee_tax(b, set_setting):
    """The consultation charge at 9% + 9% with an invented SAC; the registration fee without GST."""
    set_setting("billing.consultation_fee_tax_rate", b.scene.tax.id, organisation_id=b.org)
    set_setting("billing.consultation_fee_sac", "999312", organisation_id=b.org)
    return b.scene.tax


def _cancel(b: B, bill: Bill) -> None:
    bill.status, bill.cancel_reason = "cancelled", "Invented slip"
    bill.cancelled_by, bill.cancelled_at = b.scene.actor.user_id, datetime.now(UTC)
    b.db.flush()


# --- AC1: the consultation bill ------------------------------------------------------------------------


def test_a_consultation_bill_takes_the_charges_due_with_the_fee_settings(b, fee_tax):
    made = ok(b.consultation(), 201)
    assert made["created"] is True and made["status"] == "unpaid"
    assert (made["net"], made["round_off"], made["total"]) == ("790.00", "0.00", "790.00")
    found = b.detail(made["id"])
    reg, con = found["lines"]
    assert (reg["item_kind"], reg["rate"], reg["amount"]) == ("registration", "200.00", "200.00")
    # No tax rate set for the registration fee: a 0% line, no SAC (decision 2).
    free = (reg["cgst_pct"], reg["cgst"], reg["sgst"], reg["hsn_sac"], reg["tax_rate_id"])
    assert free == ("0.000", "0.00", "0.00", None, None)
    taxed = (con["item_kind"], con["taxable"], con["cgst"], con["sgst"], con["amount"])
    assert taxed == ("consultation", "500.00", "45.00", "45.00", "590.00")
    assert (con["hsn_sac"], con["tax_rate_id"], con["cgst_pct"]) == ("999312", fee_tax.id, "9.000")
    assert found["bill_date"] == b.scene.today().isoformat()
    row = b.db.get(Bill, made["id"])
    assert (row.kind, row.origin) == ("consultation", "clinic")
    assert (row.visit_id, row.patient_id) == (b.scene.visit.id, b.scene.patient.id)
    assert row.doctor_id == b.scene.doctor_id
    # The visit's charges are read, never changed.
    b.db.refresh(b.scene.visit)
    assert (b.scene.visit.consultation_fee_due, b.scene.visit.registration_fee_due) == (D("500"), D("200"))
    posted = b.db.scalars(select(PatientLedger).where(PatientLedger.bill_id == made["id"])).all()
    assert [(p.entry_kind, p.amount) for p in posted] == [("bill", D("790.00"))]


def test_the_charges_are_read_from_the_visit_not_recomputed_from_the_doctor(b):
    b.db.get(Doctor, b.scene.doctor_id).consultation_fee = D("900.00")
    b.db.flush()
    assert ok(b.consultation(), 201)["total"] == "700.00"


def test_a_visit_with_only_the_consultation_due_has_one_line(b):
    visit = b.scene.new_visit(consultation_fee_due=D("350.50"))
    made = ok(b.consultation(visit), 201)
    assert (made["net"], made["round_off"], made["total"]) == ("350.50", "-0.50", "350.00")
    assert [ln["item_kind"] for ln in b.detail(made["id"])["lines"]] == ["consultation"]


@pytest.mark.parametrize("fault", ["inactive", "ended", "not_started", "cess"])
def test_a_fee_tax_rate_no_longer_usable_is_refused_naming_the_fee(b, fee_tax, fault):
    if fault == "inactive":
        fee_tax.is_active = False
    elif fault == "ended":
        fee_tax.valid_to = b.scene.today() - timedelta(days=1)
    elif fault == "not_started":
        fee_tax.valid_from = b.scene.today() + timedelta(days=1)
    else:
        fee_tax.is_cess = True
    b.db.flush()
    before = counters(b.db)
    body = error(b.consultation(), 422, "fee_tax_rate_invalid")
    assert "consultation charge" in body["message"].lower()
    assert b.count(Bill) == 0 and counters(b.db) == before


def test_a_fee_tax_rate_valid_from_or_to_the_bill_date_is_taken(b, fee_tax):
    fee_tax.valid_from = fee_tax.valid_to = b.scene.today()
    b.db.flush()
    assert ok(b.consultation(), 201)["total"] == "790.00"


def test_an_unusable_registration_tax_rate_does_not_stop_a_visit_without_that_fee(b, set_setting):
    old = b.tax("Invented Old GST", "6", "6", is_active=False)
    set_setting("billing.registration_fee_tax_rate", old.id, organisation_id=b.org)
    ok(b.consultation(b.scene.new_visit(consultation_fee_due=D("500"))), 201)
    body = error(b.consultation(), 422, "fee_tax_rate_invalid")
    assert "registration fee" in body["message"].lower()


def test_a_setting_or_master_change_after_billing_leaves_the_saved_bill_unchanged(b, fee_tax):
    made = ok(b.consultation(), 201)
    before = b.detail(made["id"])
    fee_tax.cgst_pct = fee_tax.sgst_pct = D("14")
    sac = b.db.scalars(select(SettingValue).where(SettingValue.key == "billing.consultation_fee_sac")).one()
    sac.value = "111111"
    b.db.get(Doctor, b.scene.doctor_id).consultation_fee = D("999")
    b.scene.visit.consultation_fee_due = D("999")
    b.db.flush()
    b.db.expire_all()
    assert b.detail(made["id"])["lines"] == before["lines"]
    assert ok(b.consultation(), 200)["total"] == "790.00"


def test_a_free_revisit_is_refused_and_billed_when_reception_names_a_master_line(b, fee_tax):
    visit = b.scene.new_visit(consultation_fee_note="free_revisit")
    before = counters(b.db)
    error(b.consultation(visit), 409, "no_charges_due")
    error(b.consultation(visit, lines=[]), 409, "no_charges_due")
    assert counters(b.db) == before
    made = ok(b.consultation(visit, lines=[{"item_kind": "consultation"}]), 201)
    assert made["total"] == "590.00"  # the doctor master's 500.00 with GST
    b.db.refresh(visit)
    assert visit.consultation_fee_due == 0


def test_a_named_line_adds_to_the_charges_due_and_never_drops_one(b):
    visit = b.scene.new_visit(consultation_fee_due=D("400"))
    made = ok(b.consultation(visit, lines=[{"item_kind": "registration"}]), 201)
    lines = b.detail(made["id"])["lines"]
    assert [(ln["item_kind"], ln["rate"]) for ln in lines] == [
        ("registration", "200.00"),  # the doctor master's
        ("consultation", "400.00"),  # the visit's
    ]


def test_a_named_line_needs_a_kind_a_master_amount_and_no_repeat(b):
    visit = b.scene.new_visit()
    kind = {"item_kind": "consultation"}
    body = error(b.consultation(visit, lines=[{}]), 422, "required")
    assert body["field"] == "lines.0.item_kind"
    body = error(b.consultation(visit, lines=[kind, kind]), 422, "invalid_value")
    assert body["field"] == "lines.1.item_kind"
    b.db.get(Doctor, b.scene.doctor_id).consultation_fee = None
    b.db.flush()
    body = error(b.consultation(visit, lines=[kind]), 422, "rate_missing")
    assert body["field"] == "lines.0.item_kind"
    assert b.count(Bill) == 0


def test_the_visit_and_patient_checks(b, other_world):
    error(b.post(CONSULTATION, {}), 422, "required")
    error(b.post(CONSULTATION, {"visit_id": 999999999}), 404, "not_found")
    away = b.scene.new_visit(branch=b.scene.other_branch, consultation_fee_due=D("500"))
    error(b.consultation(away), 404, "not_found")
    error(b.procedure(b.line(), visit=away), 404, "not_found")
    stranger = sign_in(b.client, other_world.users["admin"].username)
    error(b.consultation(headers=stranger), 404, "not_found")
    ahead = b.scene.new_visit(consultation_fee_due=D("500"))
    ahead.visited_at = datetime.now(UTC) + timedelta(days=2)
    b.db.flush()
    error(b.consultation(ahead), 422, "invalid_value")
    outside = outside_branch(b.db, b.scene.world)
    error(b.consultation(headers={**b.admin, "x-branch-id": str(outside.id)}), 409, "outside_location")
    into = b.scene.new_patient("Invented Kept Person")
    line = b.line()
    close_patient(b.db, b.scene.patient, into, b.scene.actor.user_id)
    error(b.consultation(), 409, "patient_closed")
    error(b.procedure(line), 409, "patient_closed")
    error(b.preview(line), 409, "patient_closed")
    resting = b.scene.new_patient("Invented Resting Person")
    resting.is_active = False
    b.db.flush()
    error(b.consultation(b.scene.new_visit(resting, consultation_fee_due=D("5"))), 409, "patient_inactive")


def test_the_rights_to_bill(b):
    doctor_user = b.user("doctor")
    error(b.consultation(headers=doctor_user), 403, "forbidden")
    error(b.get(BILLS, headers=doctor_user), 403, "forbidden")
    manager = b.user("manager")  # reads, does not create by default (decision 4)
    error(b.consultation(headers=manager), 403, "forbidden")
    error(b.preview(b.line(), headers=manager), 403, "forbidden")
    ok(b.get(BILLS, headers=manager))
    ok(b.consultation(headers=b.user("reception")), 201)


# --- AC2: one bill per visit, numbers -------------------------------------------------------------------


def test_a_repeated_click_gives_one_bill(b):
    idem = key()
    first = b.consultation(idem=idem)
    again = b.consultation(idem=idem)
    assert ok(first, 201) == ok(again, 201) and again.headers["Idempotent-Replay"] == "true"
    other_key = ok(b.consultation(), 200)
    assert other_key["id"] == first.json()["id"] and other_key["created"] is False
    assert b.count(Bill) == 1
    keyless = b.post(CONSULTATION, {"visit_id": b.scene.visit.id}, idem={"Idempotency-Key": ""})
    error(keyless, 400, "idempotency_key_required")


def test_a_null_journey_is_not_the_same_request_as_a_missing_one(b):
    """The journey left out takes the appointment's; given empty it carries none: different requests."""
    idem = key()
    ok(b.consultation(idem=idem, lines=[{"item_kind": "consultation"}]), 201)
    again = b.consultation(idem=idem, lines=[{"item_kind": "consultation", "journey_id": None}])
    error(again, 409, "idempotency_key_reused")


def test_a_cancelled_consultation_bill_frees_the_visit(b):
    made = ok(b.consultation(), 201)
    _cancel(b, b.db.get(Bill, made["id"]))
    again = ok(b.consultation(), 201)
    assert again["id"] != made["id"] and again["bill_number"] != made["bill_number"]


def test_numbers_carry_the_branch_and_financial_year_and_a_refused_bill_leaves_no_gap(b):
    fy = financial_year_label(datetime.now(UTC), "Asia/Kolkata", 4)
    code = b.scene.branch.code
    first = ok(b.procedure(b.line()), 201)
    assert first["bill_number"] == f"{code}/procedure/{fy}/00001"
    before = counters(b.db)
    error(b.procedure(b.line(discount_pct="101")), 422, "invalid_value")
    error(b.procedure(b.line(journey_id=None)), 422, "journey_required")
    unpriced = b.new_procedure("Invented Unpriced", None)
    error(b.procedure(b.line(), b.line(procedure_master_id=unpriced.id)), 422, "rate_missing")
    assert counters(b.db) == before and b.count(Bill) == 1
    assert ok(b.procedure(b.line()), 201)["bill_number"].endswith("/00002")
    assert ok(b.consultation(), 201)["bill_number"] == f"{code}/consultation/{fy}/00001"


@dataclass
class Committed:
    actor: Actor
    visit_id: int
    procedure_id: int


@contextmanager
def _committed(engine) -> Iterator[Committed]:
    """An invented organisation with a branch, doctor, user, patient, today's visit with a charge due and a
    priced procedure (journeys off), committed (audit off); every row of it removed afterwards."""
    with own_session(engine) as setup:
        org_id: int | None = None
        try:
            code = "BL" + uuid.uuid4().hex[:6].upper()
            org = Organisation(code=code, name="Invented Billing Race Clinic")
            setup.add(org)
            setup.flush()
            org_id = org.id
            branch = Branch(organisation_id=org.id, code=code + "1", name="Invented Race Desk", kind="clinic")
            doc = Doctor(organisation_id=org.id, name="Dr Invented Racer")
            tax = TaxRate(organisation_id=org.id, name="Invented GST", cgst_pct=D("9"), sgst_pct=D("9"))
            user = AppUser(organisation_id=org.id, username=f"{code.lower()}.desk", full_name="Invented Desk")
            setup.add_all([branch, doc, tax, user])
            setup.flush()
            ensure_system_values(setup, org.id)
            setup.add(DoctorBranch(organisation_id=org.id, branch_id=branch.id, doctor_id=doc.id))
            person = Patient(
                organisation_id=org.id,
                branch_id=branch.id,
                patient_number=f"{code}P",
                full_name="Invented Race Payer",
                mobile="+919000091901",
            )
            procedure = ProcedureMaster(
                organisation_id=org.id,
                name="Invented Race Peel",
                clinical_type="cosmetic",
                tax_rate_id=tax.id,
                hsn_sac="999722",
            )
            off = SettingValue(organisation_id=org.id, key="journeys.enabled", scope="branch", value=False)
            setup.add_all([person, procedure, off])
            setup.flush()
            setup.add(
                ProcedureRate(
                    organisation_id=org.id,
                    procedure_master_id=procedure.id,
                    amount=D("1000"),
                    effective_from=date(2026, 1, 1),
                )
            )
            visit = Visit(
                organisation_id=org.id,
                branch_id=branch.id,
                patient_id=person.id,
                visit_number=f"{code}-OP1",
                visited_at=datetime.now(UTC),
                doctor_id=doc.id,
                consultation_fee_due=D("500"),
            )
            setup.add(visit)
            setup.flush()
            actor = Actor(
                user_id=user.id,
                organisation_id=org.id,
                branch_ids=frozenset({branch.id}),
                active_branch_id=branch.id,
                permissions=frozenset(PERMISSIONS),
            )
            setup.commit()
            yield Committed(actor, visit.id, procedure.id)
        finally:
            setup.rollback()
            if org_id is not None:
                for table in reversed(Base.metadata.sorted_tables):
                    if "organisation_id" in table.c:
                        setup.execute(delete(table).where(table.c.organisation_id == org_id))
                setup.execute(delete(Organisation).where(Organisation.id == org_id))
            setup.commit()


def _last_numbers(session: Session, org_id: int) -> dict[str, int]:
    rows = session.execute(
        select(NumberSeries.key, NumberSeriesCounter.last_number)
        .join(NumberSeriesCounter, NumberSeriesCounter.series_id == NumberSeries.id)
        .where(NumberSeries.organisation_id == org_id)
    )
    return {str(k): int(n) for k, n in rows}


def test_two_simultaneous_creates_give_one_consultation_bill_and_one_number(engine):
    with _committed(engine) as cm:
        body = ConsultationBillIn(visit_id=cm.visit_id)

        def create(session: Session) -> dict[str, Any]:
            return dict(bills.create_consultation(session, cm.actor, body))

        first, second, waited, answer = race(engine, cm, create, create)
        assert (first, second, waited) == ("ok", "ok", True)
        assert answer["created"] is False
        with own_session(engine) as check:
            rows = check.scalars(select(Bill).where(Bill.visit_id == cm.visit_id)).all()
            assert [r.id for r in rows] == [answer["id"]]
            assert _last_numbers(check, cm.actor.organisation_id)["bill.consultation"] == 1


def test_a_create_that_slipped_past_the_check_meets_the_index_and_leaves_no_gap(engine, monkeypatch):
    """The unique partial index is the backstop: the late save answers the stored bill and gives its
    number back."""
    with _committed(engine) as cm:
        body = ConsultationBillIn(visit_id=cm.visit_id)
        with own_session(engine) as one:
            one.info["actor"] = cm.actor
            stored = bills.create_consultation(one, cm.actor, body)
            one.commit()
        assert stored.get("created") is True
        with own_session(engine) as two:
            two.info["actor"] = cm.actor
            real, calls = bills.consultation_bill_of, []

            def blind_once(*args: Any) -> Any:
                calls.append(args)
                return None if len(calls) == 1 else real(*args)

            monkeypatch.setattr(bills, "consultation_bill_of", blind_once)
            late = bills.create_consultation(two, cm.actor, body)
            two.commit()
            assert len(calls) == 2
            assert (late["id"], late["created"]) == (stored["id"], False)
            assert _last_numbers(two, cm.actor.organisation_id)["bill.consultation"] == 1


def test_two_simultaneous_bills_of_one_category_get_two_numbers(engine):
    with _committed(engine) as cm:
        line = ProcedureLineIn(procedure_master_id=cm.procedure_id)
        body = ProcedureBillIn(visit_id=cm.visit_id, lines=[line])

        def create(session: Session) -> dict[str, Any]:
            return dict(bills.create_procedure(session, cm.actor, body))

        first, second, waited, _ = race(engine, cm, create, create)
        assert (first, second, waited) == ("ok", "ok", True)
        with own_session(engine) as check:
            query = select(Bill.bill_number).where(Bill.visit_id == cm.visit_id).order_by(Bill.id)
            assert [n.rsplit("/", 1)[-1] for n in check.scalars(query)] == ["00001", "00002"]


# --- AC3: the procedure bill, money and the preview ---------------------------------------------------


def test_a_procedure_bill_copies_the_rate_tax_and_names_onto_its_lines(b):
    journey = b.journey()
    made = ok(b.procedure(b.line(comment="Invented left side", quantity="2")), 201)
    amounts = (made["gross"], made["taxable"], made["cgst"], made["sgst"], made["total"])
    assert amounts == ("3000.00", "3000.00", "270.00", "270.00", "3540.00")
    (line,) = b.detail(made["id"])["lines"]
    assert (line["item_name"], line["hsn_sac"]) == ("Invented Acne Peel", "999722")
    assert (line["clinical_type"], line["entry_mode"]) == ("cosmetic", "exclusive")
    assert (line["rate"], line["quantity"], line["cgst_pct"]) == ("1500.00", "2.000", "9.000")
    assert (line["journey_id"], line["comment"]) == (journey.id, "Invented left side")
    # Later changes of the masters change nothing on the saved bill (inv#20).
    before = b.detail(made["id"])["lines"]
    b.rate(b.scene.procedure, "9999.00", b.scene.today())
    b.scene.procedure.name, b.scene.procedure.hsn_sac = "Invented Renamed", "000000"
    b.scene.tax.cgst_pct = D("14")
    b.db.flush()
    b.db.expire_all()
    assert b.detail(made["id"])["lines"] == before
    again = ok(b.procedure(b.line()), 201)
    assert b.detail(again["id"])["lines"][0]["rate"] == "9999.00"


def test_the_rate_in_force_on_the_bill_date_is_used_not_a_later_one(b):
    b.rate(b.scene.procedure, "2000.00", b.scene.today() + timedelta(days=1))
    assert ok(b.preview(b.line()))["lines"][0]["rate"] == "1500.00"


def test_inclusive_and_exclusive_entry_and_a_zero_rated_item(b):
    zero = b.tax("Invented Exempt", "0", "0")
    free = b.new_procedure("Invented Exempt Care", "250.25", tax_rate_id=zero.id)
    priced = b.new_procedure("Invented Inclusive Care", "1180.00")
    inclusive = b.line(procedure_master_id=priced.id, entry_mode="inclusive")
    made = ok(b.procedure(inclusive, b.line(procedure_master_id=free.id)), 201)
    one, two = b.detail(made["id"])["lines"]
    first = (one["taxable"], one["cgst"], one["sgst"], one["amount"])
    assert first == ("1000.00", "90.00", "90.00", "1180.00")
    assert (two["taxable"], two["cgst"], two["sgst"], two["amount"]) == ("250.25", "0.00", "0.00", "250.25")
    assert (made["net"], made["round_off"], made["total"]) == ("1430.25", "-0.25", "1430.00")


@pytest.mark.parametrize(
    ("rate", "total", "round_off"),
    [("2500.50", "2500.00", "-0.50"), ("2501.50", "2502.00", "0.50"), ("2500.51", "2501.00", "0.49")],
)
def test_the_total_rounds_half_to_even_with_the_round_off_stored(b, rate, total, round_off):
    zero = b.tax("Invented Exempt", "0", "0")
    item = b.new_procedure("Invented Round Care", rate, tax_rate_id=zero.id)
    made = ok(b.procedure(b.line(procedure_master_id=item.id)), 201)
    assert (made["net"], made["total"], made["round_off"]) == (rate, total, round_off)
    row = b.db.get(Bill, made["id"])
    assert (row.net, row.total, row.round_off) == (D(rate), D(total), D(round_off))


def test_igst_of_the_master_is_never_charged_on_a_bill_inside_the_state(b):
    b.scene.tax.igst_pct = D("18")
    b.db.flush()
    made = ok(b.procedure(b.line()), 201)
    assert (made["igst"], made["total"]) == ("0.00", "1770.00")


def test_a_line_that_cannot_be_priced_is_refused_naming_the_line(b, other_world):
    today = b.scene.today()
    off = b.tax("Invented Off", "9", "9", is_active=False)
    ended = b.tax("Invented Ended", "9", "9", valid_to=today - timedelta(days=1))
    cess = b.tax("Invented Cess", "1", "1", is_cess=True)
    foreign = other_world.organisation.id
    future = b.new_procedure("Invented P0", None)
    b.rate(future, "100", today + timedelta(days=1))
    cases = [
        (future, "rate_missing"),
        (b.new_procedure("Invented P1", None), "rate_missing"),
        (b.new_procedure("Invented P2", tax_rate_id=None), "tax_rate_missing"),
        (b.new_procedure("Invented P3", hsn_sac=None), "hsn_sac_missing"),
        (b.new_procedure("Invented P4", hsn_sac="  "), "hsn_sac_missing"),
        (b.new_procedure("Invented P5", is_active=False), "invalid_value"),
        (b.new_procedure("Invented P6", tax_rate_id=off.id), "tax_rate_missing"),
        (b.new_procedure("Invented P7", tax_rate_id=ended.id), "tax_rate_missing"),
        (b.new_procedure("Invented P8", tax_rate_id=cess.id), "tax_rate_missing"),
        (b.new_procedure("Invented P9", organisation_id=foreign, tax_rate_id=None), "invalid_value"),
    ]
    before = counters(b.db)
    for procedure, code in cases:
        for call in (b.procedure, b.preview):
            body = error(call(b.line(), b.line(procedure_master_id=procedure.id)), 422, code)
            assert body["field"] == "lines.1.procedure_master_id", (procedure.name, body)
    assert b.count(Bill) == 0 and counters(b.db) == before


def test_a_bill_needs_lines_and_takes_at_most_the_cap(b):
    error(b.procedure(), 422, "required")
    body = error(b.procedure({"journey_id": b.journey().id}), 422, "required")
    assert body["field"] == "lines.0.procedure_master_id"
    error(b.procedure(*[b.line()] * (rules.MAX_LINES + 1)), 422, "too_many")
    error(b.procedure(b.line(quantity="0")), 422, "invalid_value")
    assert b.count(Bill) == 0


def test_an_amount_past_the_money_columns_is_refused_the_same_by_the_preview_and_the_save(b):
    for call in (b.preview, b.procedure):
        body = error(call(b.line(quantity="999999999")), 422, "out_of_range")
        assert body["field"] == "lines.0.quantity"


def test_the_preview_equals_the_save_and_writes_nothing(b):
    corporate = b.corporate("Invented Corp", "12.5")
    lines = [
        b.line(quantity="1.5", entry_mode="inclusive", comment="Invented note"),
        b.line(quantity="0.333"),
        b.line(corporate_discount_id=corporate.id),
    ]
    tables = (Bill, BillLine, PatientLedger, AuditLog, IdempotencyRequest)
    before = [b.count(m) for m in tables], counters(b.db)
    seen = ok(b.preview(*lines))
    b.db.flush()
    assert ([b.count(m) for m in tables], counters(b.db)) == before
    made = ok(b.procedure(*lines), 201)
    found = b.detail(made["id"])
    assert seen["lines"] == found["lines"]
    assert {k: seen[k] for k in MONEY} == {k: found[k] for k in MONEY} == {k: made[k] for k in MONEY}
    assert seen["total_in_words"] == found["total_in_words"]
    assert seen["total_in_words"].startswith("Rupees ")


def _floats(value: Any) -> list[Any]:
    if isinstance(value, float):
        return [value]
    if isinstance(value, dict):
        return [f for v in value.values() for f in _floats(v)]
    if isinstance(value, list):
        return [f for v in value for f in _floats(v)]
    return []


def test_money_leaves_as_strings_and_never_as_a_float(b):
    made = ok(b.procedure(b.line()), 201)
    answers = [
        made,
        ok(b.preview(b.line())),
        b.detail(made["id"]),
        ok(b.get(BILLS)),
        ok(b.get(f"{API}/visits")),
        ok(b.get(f"{API}/options")),
        *b.db.scalars(select(IdempotencyRequest.response_body)).all(),
    ]
    for answer in answers:
        assert _floats(answer) == []
    assert made["total"] == "1770.00"


@pytest.mark.parametrize(
    "value", [100, 100.5, "1e3", "-5", "10.001", "", " 10", "10\n", "٣", True, ["1"], "NaN"]
)
def test_an_amount_must_be_a_decimal_string(b, value):
    for call in (b.preview, b.procedure):
        body = error(call(b.line(discount_amount=value)), 422, "invalid_value")
        assert body["field"] == "discount_amount"
    assert b.count(Bill) == 0


def test_a_float_quantity_is_refused_and_a_whole_number_or_text_taken(b):
    error(b.preview(b.line(quantity=1.5)), 422, "invalid_value")
    error(b.preview(b.line(discount_pct=1.5)), 422, "invalid_value")
    assert ok(b.preview(b.line(quantity=2)))["total"] == "3540.00"
    assert ok(b.preview(b.line(quantity="1.125")))["gross"] == "1687.50"


def test_cess_is_charged_only_while_the_setting_is_on(b, set_setting):
    cess = b.tax("Invented Cess", "0.5", "0.5", is_cess=True)
    line = b.line(cess_tax_rate_id=cess.id)
    body = error(b.procedure(line), 422, "invalid_value")
    assert body["field"] == "lines.0.cess_tax_rate_id"
    set_setting("billing.cess_on_new_bills", True, organisation_id=b.org)
    error(b.procedure(b.line(cess_tax_rate_id=b.scene.tax.id)), 422, "invalid_value")  # not a cess rate
    made = ok(b.procedure(line), 201)
    amounts = (made["cgst"], made["sgst"], made["cess"], made["total"])
    assert amounts == ("135.00", "135.00", "15.00", "1785.00")
    assert ok(b.procedure(b.line()), 201)["cess"] == "0.00"


# --- AC4: discounts ---------------------------------------------------------------------------------------


def test_the_highest_role_limit_applies_and_above_it_the_limit_is_stated(b, set_setting):
    roles = b.scene.world.roles
    set_setting(LIMIT, "10", organisation_id=b.org, role_id=roles["reception"].id)
    set_setting(LIMIT, "25.5", organisation_id=b.org, role_id=roles["pharmacist"].id)
    desk, both = b.user("reception"), b.user("reception", "pharmacist")
    ok(b.procedure(b.line(discount_pct="10"), headers=desk), 201)
    ok(b.procedure(b.line(discount_amount="150.00"), headers=desk), 201)
    before = counters(b.db)
    for over in ({"discount_pct": "10.01"}, {"discount_amount": "150.01"}):
        for call in (b.procedure, b.preview):
            body = error(call(b.line(**over), headers=desk), 422, "discount_over_limit")
            assert body["message"] == "Your discount limit is 10%."
            assert body["field"].startswith("lines.0.")
    assert counters(b.db) == before
    made = ok(b.procedure(b.line(discount_pct="25.5"), headers=both), 201)
    assert (made["discount"], made["taxable"]) == ("382.50", "1117.50")
    body = error(b.procedure(b.line(discount_pct="26"), headers=both), 422, "discount_over_limit")
    assert body["message"] == "Your discount limit is 25.5%."


def test_a_user_with_no_limit_gives_no_discount(b):
    desk = b.user("reception")
    body = error(b.procedure(b.line(discount_pct="0.5"), headers=desk), 422, "discount_over_limit")
    assert body["message"] == "Your discount limit is 0%."
    ok(b.procedure(b.line(discount_pct="0"), headers=desk), 201)


def test_a_corporate_discount_takes_the_master_percent_and_keeps_its_name(b):
    corporate = b.corporate("Invented Corp Plan", "20")
    off = b.corporate("Invented Old Plan", "5", is_active=False)
    desk = b.user("reception")  # no limit of its own
    made = ok(b.procedure(b.line(corporate_discount_id=corporate.id), headers=desk), 201)
    corporate.name, corporate.percent = "Invented Renamed Plan", D("1")
    b.db.flush()
    (line,) = b.detail(made["id"])["lines"]
    assert (line["corporate_discount_name"], line["discount_pct"]) == ("Invented Corp Plan", "20.000")
    assert (line["discount"], line["amount"]) == ("300.00", "1416.00")
    body = error(b.procedure(b.line(corporate_discount_id=off.id)), 422, "invalid_value")
    assert body["field"] == "lines.0.corporate_discount_id"


def test_a_line_takes_one_discount_and_never_more_than_its_amount(b):
    corporate = b.corporate("Invented Corp Plan", "20")
    error(b.procedure(b.line(discount_pct="5", discount_amount="5.00")), 422, "invalid_value")
    error(b.procedure(b.line(discount_pct="5", corporate_discount_id=corporate.id)), 422, "invalid_value")
    body = error(b.procedure(b.line(discount_amount="1500.01")), 422, "invalid_value")
    assert body["field"] == "lines.0.discount_amount"
    made = ok(b.procedure(b.line(discount_pct="100")), 201)  # the administrator's 100%
    assert (made["total"], made["status"], made["balance"]) == ("0.00", "paid", "0.00")
    assert b.db.get(Bill, made["id"]).settled_at is not None


# --- Decision 7: the role limits written once --------------------------------------------------------------


def _limits(db: Session, org: int) -> dict[int, tuple[Any, bool]]:
    rows = db.scalars(
        select(SettingValue).where(SettingValue.organisation_id == org, SettingValue.key == LIMIT)
    )
    return {int(r.role_id or 0): (r.value, r.is_active) for r in rows}


def test_a_new_organisation_gets_the_manager_and_admin_limits_and_no_other(db, world):
    found = _limits(db, world.organisation.id)
    assert set(found) == {world.roles["admin"].id, world.roles["manager"].id}
    assert all(D(str(value)) == 100 and active for value, active in found.values())


def test_a_changed_or_cleared_limit_is_never_overwritten_by_a_later_sync(db, world):
    org, roles = world.organisation.id, world.roles
    assert len(_limits(db, org)) == 2
    admin = Actor(
        user_id=world.users["admin"].id,
        organisation_id=org,
        all_branches=True,
        permissions=frozenset(PERMISSIONS),
    )
    change_setting(db, admin, LIMIT, value="40", version=1, target=Target(role_id=roles["manager"].id))
    reset_setting(db, admin, LIMIT, version=1, target=Target(role_id=roles["admin"].id))
    for _ in range(2):
        sync_permissions(db)
        seed_roles(db, org)
    found = _limits(db, org)
    assert D(str(found[roles["manager"].id][0])) == 40
    assert found[roles["admin"].id][1] is False
    assert len(found) == 2


def test_an_existing_organisation_gets_the_limits_at_its_next_sync(db, world):
    org = world.organisation.id
    db.execute(delete(SettingValue).where(SettingValue.organisation_id == org, SettingValue.key == LIMIT))
    sync_permissions(db)
    found = _limits(db, org)
    assert set(found) == {world.roles["admin"].id, world.roles["manager"].id}
    assert all(D(str(value)) == 100 and active for value, active in found.values())


# --- AC4: journeys and the payment head --------------------------------------------------------------------


def test_a_procedure_line_needs_an_active_journey_of_the_patient(b):
    body = error(b.procedure(b.line(), b.line(journey_id=None)), 422, "journey_required")
    assert body["field"] == "lines.1.journey_id"
    for status in ("on_hold", "completed", "discontinued"):
        held = b.journey(status=status)
        body = error(b.procedure(b.line(journey_id=held.id)), 409, "journey_not_active")
        assert body["field"] == "lines.0.journey_id"
    other = b.journey(b.scene.new_patient("Invented Someone Else"))
    error(b.procedure(b.line(journey_id=other.id)), 404, "not_found")
    away = b.journey(branch=b.scene.other_branch)
    error(b.procedure(b.line(journey_id=away.id)), 404, "not_found")
    error(b.procedure(b.line(journey_id=999999999)), 404, "not_found")
    error(b.consultation(lines=[{"item_kind": "consultation", "journey_id": other.id}]), 404, "not_found")
    assert b.count(Bill) == 0


def _booked(b: B, visit: Visit, journey: TreatmentJourney, at: time = time(10)) -> None:
    """The visit's appointment today, arrived, under ``journey``."""
    who, doc = b.scene.patient, b.db.get(Doctor, b.scene.doctor_id)
    row = appointment(b.db, who, doc, b.scene.today(), at, status="arrived")
    row.visit_id, row.journey_id = visit.id, journey.id
    b.db.flush()


def test_fee_lines_take_the_appointments_journey_another_one_or_none(b):
    booked = b.journey()
    _booked(b, b.scene.visit, booked)
    made = ok(b.consultation(), 201)
    assert [ln["journey_id"] for ln in b.detail(made["id"])["lines"]] == [booked.id, booked.id]

    second = b.scene.new_visit(consultation_fee_due=D("500"), registration_fee_due=D("200"))
    other = b.journey(status="on_hold")
    other.status = "active"
    _booked(b, second, booked, time(11))
    lines = [
        {"item_kind": "registration", "journey_id": None},
        {"item_kind": "consultation", "journey_id": other.id},
    ]
    made = ok(b.consultation(second, lines=lines), 201)
    assert [ln["journey_id"] for ln in b.detail(made["id"])["lines"]] == [None, other.id]

    # No appointment, no journey: a first consultation may stay empty.
    third = b.scene.new_visit(consultation_fee_due=D("500"))
    made = ok(b.consultation(third), 201)
    assert b.detail(made["id"])["lines"][0]["journey_id"] is None


def test_an_appointments_journey_no_longer_active_is_not_taken_by_default(b):
    booked = b.journey()
    _booked(b, b.scene.visit, booked)
    booked.status = "on_hold"
    b.db.flush()
    made = ok(b.consultation(), 201)
    assert {ln["journey_id"] for ln in b.detail(made["id"])["lines"]} == {None}


def test_with_journeys_off_no_line_carries_one(b, set_setting):
    booked = b.journey()
    _booked(b, b.scene.visit, booked)
    set_setting("journeys.enabled", False, organisation_id=b.org, branch_id=b.scene.branch.id)
    made = ok(b.procedure(b.line(journey_id=None)), 201)
    assert b.detail(made["id"])["lines"][0]["journey_id"] is None
    error(b.procedure(b.line(journey_id=booked.id)), 409, "journeys_disabled")
    made = ok(b.consultation(), 201)
    assert {ln["journey_id"] for ln in b.detail(made["id"])["lines"]} == {None}


def test_the_payment_head_is_required_by_the_setting_and_must_be_one_of_the_branch(b, set_setting):
    good = b.head()
    wrong = [
        b.head("Invented Ward", is_payment_head=False),
        b.head("Invented Closed Desk", is_active=False),
        b.head("Invented Far Desk", branch_id=b.scene.other_branch.id),
    ]
    for head in wrong:
        body = error(b.procedure(b.line(), payment_head_id=head.id), 422, "invalid_value")
        assert body["field"] == "payment_head_id"
    ok(b.procedure(b.line()), 201)  # optional while the setting is off
    set_setting("billing.payment_head_required", True, organisation_id=b.org)
    before = counters(b.db)
    for r in (b.procedure(b.line()), b.consultation()):
        assert error(r, 422, "required")["field"] == "payment_head_id"
    assert counters(b.db) == before
    made = ok(b.consultation(payment_head_id=good.id), 201)
    assert b.detail(made["id"])["payment_head"] == {"id": good.id, "name": good.name}
    ok(b.preview(b.line()))  # the live totals do not wait for the payment head


# --- AC5: options, reads, audit, privacy --------------------------------------------------------------------


def test_the_options(b, set_setting):
    head = b.head()
    b.head("Invented Ward", is_payment_head=False)
    b.corporate("Invented Corp", "7.5")
    b.new_procedure("Invented Hidden", is_active=False)
    set_setting(LIMIT, "12.5", organisation_id=b.org, role_id=b.scene.world.roles["reception"].id)
    found = ok(b.get(f"{API}/options", headers=b.user("reception")))
    assert {c["code"] for c in found["bill_categories"]} == {"consultation", "procedure"}
    modes = {m["name"]: m["needs_reference"] for m in found["payment_modes"]}
    assert modes == {"Cash": False, "Invented Card": True}
    assert found["corporate_discounts"][0]["percent"] == "7.5"
    assert found["payment_heads"] == [{"id": head.id, "name": head.name}]
    assert [h["name"] for h in found["expense_heads"]] == ["Invented Tea"]
    assert [p["name"] for p in found["procedures"]] == ["Invented Acne Peel"]
    assert found["discount_limit"] == "12.5"
    assert (found["payment_head_required"], found["opening_cash_entry"]) == (False, True)
    assert found["journeys_enabled"] is True and found["today"] == b.scene.today().isoformat()
    assert found["can"]["billing.create"] is True and found["can"]["billing.cancel"] is False
    assert found["cess_rates"] == []


def test_the_visits_to_bill(b):
    other = b.scene.new_patient("Invented Second Payer")
    free = b.scene.new_visit(other, consultation_fee_note="free_revisit")
    b.scene.new_visit(branch=b.scene.other_branch, consultation_fee_due=D("500"))
    old = b.scene.new_visit(consultation_fee_due=D("300"))
    old.visited_at = datetime.now(UTC) - timedelta(days=3)
    b.db.flush()
    found = ok(b.get(f"{API}/visits"))
    rows = {r["id"]: r for r in found["items"]}
    assert set(rows) == {b.scene.visit.id, free.id} and found["total"] == 2
    due = rows[b.scene.visit.id]
    assert (due["registration_fee_due"], due["consultation_fee_due"]) == ("200.00", "500.00")
    assert due["to_bill"] is True and due["bills"] == []
    assert rows[free.id]["to_bill"] is False
    assert rows[free.id]["consultation_fee_note"] == "free_revisit"
    made = ok(b.consultation(), 201)
    ok(b.procedure(b.line()), 201)
    due = {r["id"]: r for r in ok(b.get(f"{API}/visits"))["items"]}[b.scene.visit.id]
    assert due["to_bill"] is False
    assert {x["kind"] for x in due["bills"]} == {"consultation", "procedure"}
    assert made["bill_number"] in {x["bill_number"] for x in due["bills"]}
    day = (b.scene.today() - timedelta(days=3)).isoformat()
    assert [r["id"] for r in ok(b.get(f"{API}/visits", date=day))["items"]] == [old.id]
    by_number = ok(b.get(f"{API}/visits", q=other.patient_number.lower()))
    assert [r["id"] for r in by_number["items"]] == [free.id]
    by_op = ok(b.get(f"{API}/visits", q=b.scene.visit.visit_number))
    assert [r["id"] for r in by_op["items"]] == [b.scene.visit.id]


def test_the_bill_list_filters(b):
    other = b.scene.new_patient("Invented Second Payer")
    fee = [Line(rate=D("500"), item_kind="consultation")]
    first = make_bill(b.scene, fee, kind="consultation")
    old = make_bill(b.scene, bill_date=b.scene.today() - timedelta(days=5))
    theirs = make_bill(b.scene, visit=b.scene.new_visit(other))
    away = make_bill(b.scene, visit=b.scene.new_visit(branch=b.scene.other_branch))
    make_payment(b.scene, D("100"), bill=theirs)

    def ids(**params: Any) -> set[int]:
        return {r["id"] for r in ok(b.get(BILLS, **params))["items"]}

    assert ids() == {first.id, old.id, theirs.id, away.id}
    assert ids(tab="today") == {first.id, theirs.id}
    assert ids(category="consultation") == {first.id}
    assert ids(category="nothing") == set()
    assert ids(status="part_paid") == {theirs.id}
    assert ids(status="cancelled") == set()
    assert ids(patient_id=other.id) == {theirs.id}
    assert ids(doctor_id=b.scene.doctor_id) == {first.id, old.id, theirs.id, away.id}
    assert ids(doctor_id=999999) == set()
    day = b.scene.today().isoformat()
    assert ids(**{"from": day}) == {first.id, theirs.id, away.id}
    assert ids(to=(b.scene.today() - timedelta(days=1)).isoformat()) == {old.id}
    assert ids(**{"from": day, "to": day, "patient_id": b.scene.patient.id}) == {first.id, away.id}
    assert b.get(BILLS, status="lost").status_code == 422
    row = next(r for r in ok(b.get(BILLS))["items"] if r["id"] == theirs.id)
    money = (row["total"], row["received"], row["balance"], row["status"])
    assert money == ("1770.00", "100.00", "1670.00", "part_paid")
    assert row["patient"]["full_name"] == "Invented Second Payer"
    # A user of one branch sees that branch only.
    desk = b.user("reception")
    assert {r["id"] for r in ok(b.get(BILLS, headers=desk))["items"]} == {first.id, old.id, theirs.id}


def test_one_bill_with_its_payments_refunds_versions_and_flags(b, other_world):
    bill = make_bill(b.scene)
    can = b.detail(bill.id)["can"]
    assert (can["edit"], can["cancel"], can["collect"], can["refund"]) == (True, True, True, False)
    make_payment(b.scene, D("1770"), bill=bill, mode=b.scene.card, reference="4242")
    refund = make_refund(b.scene, bill, D("70"))
    version = BillVersion(
        organisation_id=b.org, branch_id=bill.branch_id, bill_id=bill.id, number=1, snapshot={}, reason="Slip"
    )
    b.db.add(version)
    b.db.flush()
    found = b.detail(bill.id)
    (paid,) = found["allocations"]
    assert (paid["amount"], paid["modes"]) == ("1770.00", [{"name": "Invented Card", "amount": "1770.00"}])
    assert [(r["id"], r["amount"], r["mode"]) for r in found["refunds"]] == [(refund.id, "70.00", "Cash")]
    assert [(v["number"], v["reason"]) for v in found["versions"]] == [(1, "Slip")]
    assert (found["received"], found["balance"]) == ("1700.00", "70.00")
    can = found["can"]
    assert (can["edit"], can["cancel"], can["collect"], can["refund"]) == (False, False, True, True)
    assert found["patient"]["patient_number"] == b.scene.patient.patient_number
    assert found["visit"]["visit_number"] == b.scene.visit.visit_number
    assert found["doctor"]["name"] == "Dr Invented Billing"
    desk = b.user("reception")
    can = ok(b.get(f"{BILLS}/{bill.id}", headers=desk))["can"]
    assert can["refund"] is False and can["collect"] is True
    error(b.get(f"{BILLS}/999999999"), 404, "not_found")
    stranger = sign_in(b.client, other_world.users["admin"].username)
    error(b.get(f"{BILLS}/{bill.id}", headers=stranger), 404, "not_found")
    away = make_bill(b.scene, visit=b.scene.new_visit(branch=b.scene.other_branch))
    error(b.get(f"{BILLS}/{away.id}", headers=desk), 404, "not_found")
    assert b.detail(away.id)["can"]["edit"] is False  # not the active branch


def test_a_cancelled_or_old_bill_offers_no_change(b):
    old = make_bill(b.scene, bill_date=b.scene.today() - timedelta(days=1))
    can = b.detail(old.id)["can"]
    assert can["cancel"] is False and can["edit"] is True
    _cancel(b, old)
    found = b.detail(old.id)
    assert (found["balance"], found["status"]) == ("0.00", "cancelled")
    assert found["cancel_reason"] == "Invented slip"
    assert not any(found["can"][k] for k in ("edit", "cancel", "collect", "refund"))


def test_a_bill_is_audited_with_its_free_text_masked(b):
    made = ok(b.procedure(b.line(comment=SECRET)), 201)
    line = b.db.scalars(select(BillLine).where(BillLine.bill_id == made["id"])).one()
    assert line.comment == SECRET and line.created_by == b.scene.actor.user_id
    tables = ("bill", "bill_line", "patient_ledger")
    rows = {
        r.table_name: r
        for r in b.db.scalars(
            select(AuditLog).where(AuditLog.action == "insert", AuditLog.table_name.in_(tables))
        )
    }
    assert set(rows) == set(tables)
    assert rows["bill_line"].after["comment"] == MASK
    assert rows["bill"].user_id == b.scene.actor.user_id
    assert SECRET not in json.dumps([r.after for r in rows.values()])
    stored = json.dumps(b.db.scalars(select(IdempotencyRequest.response_body)).all())
    assert SECRET not in stored and b.scene.patient.full_name not in stored


def test_no_typed_value_reaches_an_error_body_or_the_log(b, caplog):
    line = b.line(comment=SECRET)
    unjourneyed = b.line(comment=SECRET, journey_id=None)
    caplog.set_level(logging.DEBUG)
    ok(b.procedure(line), 201)
    texts = [
        r.text
        for r in (
            b.procedure({**line, "comment": SECRET + "\x07"}),
            b.procedure({**line, "comment": SECRET * 40}),
            b.procedure({**line, "discount_amount": SECRET}),
            b.procedure({**line, "quantity": SECRET}),
            b.procedure({**line, "entry_mode": SECRET}),
            b.procedure(unjourneyed),
            b.procedure(line, payment_head_id=999999999),
            b.consultation(lines=[{"item_kind": SECRET}]),
        )
    ]
    assert all('"error"' in t for t in texts)
    texts.append(caplog.text)
    assert not [t for t in texts if SECRET in t]
