"""Edit a bill while unpaid with versions, and cancel (F-11-T5; task #100; Master PRD F-11-T04; PRD #95
req. 13, 14; REQ-BIL-005, REQ-PRT-005; BR-BIL-046; AC-BIL-03; tech spec #95 §Architecture (edit while
unpaid, cancel), §Contracts (change routes), §Testing T5).

AC1 the edit with its versions, its refusals and the ledger difference; AC2 (AC-BIL-03) the cancel, its
refusals and the cancelled bill kept; AC3 an edit racing a payment with two real sessions, and versions
append-only; AC4 the "Bill edited" and "Bill cancelled" activity types and a cancelled consultation bill
freeing its visit. Payments are built by T4 in parallel: a payment here is written directly (the factory,
or ``_pay`` under the same locks), and the checks read the bill's stored amounts. Every name, number and
amount is invented (inv#8).
"""

import json
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.permissions import PERMISSIONS
from app.core.request_context import Actor
from app.devdata.synthetic import Synthetic
from app.models.base import Base
from app.modules.access.models import AppUser
from app.modules.audit.models import AuditLog
from app.modules.audit.service import MASK
from app.modules.auth.models import IdempotencyRequest
from app.modules.billing import access, bills, changes, daylock, ledger, rules
from app.modules.billing.models import (
    Bill,
    BillLine,
    BillVersion,
    Payment,
    PaymentAllocation,
    PaymentModeLine,
)
from app.modules.billing.schemas import ProcedureBillIn, ProcedureLineIn
from app.modules.journeys.models import TreatmentJourney
from app.modules.masters.models.billing import TaxRate
from app.modules.masters.models.doctors import Doctor, DoctorBranch
from app.modules.masters.models.lists import PaymentMode
from app.modules.masters.models.treatments import ProcedureMaster, ProcedureRate, TreatmentCategory
from app.modules.masters.system_values import ensure_system_values
from app.modules.org.models import Branch, Organisation
from app.modules.patients import service as patients
from app.modules.patients.models import Patient, PatientLedger, Visit
from app.modules.settings.models import SettingValue
from app.modules.settings.numbering import next_number
from tests.appointments_support import error, ok
from tests.billing_factory import (
    BillingScene,
    Line,
    make_bill,
    make_close,
    make_payment,
    make_refund,
    make_scene,
)
from tests.conftest import PASSWORD, sign_in
from tests.journeys_support import own_session, race

D = Decimal
API = "/api/v1/billing"
BILLS = f"{API}/bills"
ACTIVITY = "/api/v1/admin/activity"
SECRET = "Invented Zelmora reason 4471"  # free text: masked in every audit row
_SEEDS = iter(range(700, 800))  # one seed per invented user, so their mobiles differ


def key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


@dataclass
class C:
    """The billing scene with the routes: an administrator signed in, the procedure priced 1,500.00
    since 30 days ago, 9% + 9% GST."""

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

    def journey(self) -> TreatmentJourney:
        found = self.db.scalars(
            select(TreatmentJourney)
            .where(
                TreatmentJourney.patient_id == self.scene.patient.id,
                TreatmentJourney.status == "active",
                TreatmentJourney.branch_id == self.scene.branch.id,
            )
            .order_by(TreatmentJourney.id)
        ).first()
        if found is not None:
            return found
        row = TreatmentJourney(
            organisation_id=self.org,
            branch_id=self.scene.branch.id,
            patient_id=self.scene.patient.id,
            treatment_category_id=self.category.id,
            treatment_id=self.scene.procedure.id,
            doctor_id=self.scene.doctor_id,
            start_date=self.scene.today(),
            status="active",
            origin="patient",
        )
        self.db.add(row)
        self.db.flush()
        return row

    def line(self, **over: Any) -> dict[str, Any]:
        return {"procedure_master_id": self.scene.procedure.id, "journey_id": self.journey().id, **over}

    def procedure_bill(self, *lines: dict[str, Any]) -> dict[str, Any]:
        body = {"visit_id": self.scene.visit.id, "lines": list(lines) or [self.line()]}
        return ok(self.client.post(f"{BILLS}/procedure", json=body, headers={**self.admin, **key()}), 201)

    def consultation_bill(self) -> Any:
        body = {"visit_id": self.scene.visit.id}
        return self.client.post(f"{BILLS}/consultation", json=body, headers={**self.admin, **key()})

    def edit(self, bill_id: int, headers=None, idem=None, **body: Any) -> Any:
        return self.client.put(
            f"{BILLS}/{bill_id}", json=body, headers={**(headers or self.admin), **(idem or key())}
        )

    def cancel(self, bill_id: int, headers=None, idem=None, **body: Any) -> Any:
        return self.client.post(
            f"{BILLS}/{bill_id}/cancel", json=body, headers={**(headers or self.admin), **(idem or key())}
        )

    def detail(self, bill_id: int) -> dict[str, Any]:
        return ok(self.client.get(f"{BILLS}/{bill_id}", headers=self.admin))

    def version_of(self, bill_id: int) -> int:
        return int(self.detail(bill_id)["version"])

    def rate(self, amount: str, since: date) -> None:
        self.db.add(
            ProcedureRate(
                organisation_id=self.org,
                procedure_master_id=self.scene.procedure.id,
                amount=D(amount),
                effective_from=since,
            )
        )
        self.db.flush()

    def user(self, *roles: str) -> dict[str, str]:
        name = f"inv.{uuid.uuid4().hex[:10]}"
        Synthetic(self.db, seed=next(_SEEDS)).user(
            self.scene.world.organisation,
            name,
            PASSWORD,
            roles=[self.scene.world.roles[r] for r in roles],
            branches=[self.scene.branch],
        )
        return sign_in(self.client, name)

    def ledger(self, bill_id: int) -> list[tuple[str, Decimal]]:
        rows = self.db.scalars(
            select(PatientLedger).where(PatientLedger.bill_id == bill_id).order_by(PatientLedger.id)
        )
        return [(r.entry_kind, r.amount) for r in rows]

    def versions(self, bill_id: int) -> list[BillVersion]:
        return list(
            self.db.scalars(
                select(BillVersion).where(BillVersion.bill_id == bill_id).order_by(BillVersion.number)
            )
        )


@pytest.fixture
def c(client, db, world) -> C:
    scene = make_scene(db, world)
    category = TreatmentCategory(organisation_id=scene.org, name="Invented Acne Care")
    db.add(category)
    db.flush()
    made = C(client, scene, sign_in(client, world.users["admin"].username), category)
    made.rate("1500.00", scene.today() - timedelta(days=30))
    return made


def _stored(c: C, bill_id: int) -> tuple[Any, ...]:
    c.db.expire_all()
    bill = c.db.get(Bill, bill_id)
    assert bill is not None
    return (bill.status, bill.total, bill.version, bill.edit_count, bill.cancel_reason, bill.bill_number)


# --- AC1: edit while unpaid ------------------------------------------------------------------------------


def test_an_edit_while_unpaid_keeps_version_one_with_who_when_and_why(c):
    made = c.procedure_bill()
    assert made["total"] == "1770.00"
    edited = ok(c.edit(made["id"], version=made["version"], reason=SECRET, lines=[c.line(quantity="2")]))
    assert edited["bill_number"] == made["bill_number"] and edited["id"] == made["id"]
    assert (edited["gross"], edited["cgst"], edited["sgst"], edited["total"]) == (
        "3000.00", "270.00", "270.00", "3540.00",
    )  # fmt: skip
    assert edited["status"] == "unpaid" and edited["version"] > made["version"]
    found = c.detail(made["id"])
    assert found["bill_number"] == made["bill_number"] and found["edit_count"] == 1
    assert [(ln["quantity"], ln["amount"]) for ln in found["lines"]] == [("2.000", "3540.00")]
    admin = c.db.get(AppUser, c.scene.world.users["admin"].id)
    assert found["edited_by"] == admin.full_name and found["edited_at"] is not None
    assert [(v["number"], v["reason"], v["edited_by"]) for v in found["versions"]] == [
        (1, SECRET, admin.full_name)
    ]
    first = ok(c.client.get(f"{BILLS}/{made['id']}/versions/1", headers=c.admin))
    assert (first["number"], first["reason"], first["edited_by"]) == (1, SECRET, admin.full_name)
    assert first["edited_at"] is not None
    snap = first["snapshot"]
    assert (snap["bill_number"], snap["total"], snap["version"]) == (
        made["bill_number"], "1770.00", made["version"],
    )  # fmt: skip
    assert [(ln["quantity"], ln["amount"]) for ln in snap["lines"]] == [("1.000", "1770.00")]
    error(c.client.get(f"{BILLS}/{made['id']}/versions/2", headers=c.admin), 404, "not_found")
    # The old line is kept, deactivated (inv#5); the ledger posts the difference.
    lines = c.db.scalars(select(BillLine).where(BillLine.bill_id == made["id"]).order_by(BillLine.id)).all()
    assert [(ln.is_active, ln.quantity) for ln in lines] == [(False, D("1.000")), (True, D("2.000"))]
    assert c.ledger(made["id"]) == [("bill", D("1770.00")), ("bill_adjust", D("1770.00"))]


def test_an_edit_takes_the_rates_in_force_on_the_bills_date(c):
    yesterday = c.scene.today() - timedelta(days=1)
    bill = make_bill(c.scene, [Line(rate=D("1500.00"))], bill_date=yesterday)
    c.rate("2000.00", c.scene.today())  # a rate from today does not reach yesterday's bill
    edited = ok(c.edit(bill.id, version=bill.version, reason="Invented fix", lines=[c.line(quantity="2")]))
    assert edited["bill_date"] == yesterday.isoformat() and edited["total"] == "3540.00"
    assert [ln["rate"] for ln in c.detail(bill.id)["lines"]] == ["1500.00"]


def test_a_smaller_edit_posts_a_negative_difference(c):
    made = c.procedure_bill(c.line(quantity="2"))
    ok(c.edit(made["id"], version=made["version"], reason="Invented fix", lines=[c.line()]))
    assert c.ledger(made["id"]) == [("bill", D("3540.00")), ("bill_adjust", D("-1770.00"))]


def test_a_consultation_bill_is_edited_from_its_fee_lines_and_no_difference_posts_nothing(c):
    made = ok(c.consultation_bill(), 201)
    journey = c.journey()
    lines = [{"item_kind": "consultation", "journey_id": journey.id}]
    edited = ok(c.edit(made["id"], version=made["version"], reason="Invented journey", lines=lines))
    assert edited["total"] == made["total"] == "700.00"
    found = c.detail(made["id"])
    assert [(ln["item_kind"], ln["journey_id"]) for ln in found["lines"]] == [
        ("registration", None), ("consultation", journey.id),
    ]  # fmt: skip
    assert c.ledger(made["id"]) == [("bill", D("700.00"))]


def test_versions_are_appended_and_never_rewritten(c):
    made = c.procedure_bill()
    one = ok(
        c.edit(made["id"], version=made["version"], reason="Invented first", lines=[c.line(quantity="2")])
    )
    first = c.versions(made["id"])[0]
    kept = (first.number, json.dumps(first.snapshot, sort_keys=True), first.reason, first.version)
    ok(c.edit(made["id"], version=one["version"], reason="Invented second", lines=[c.line(quantity="3")]))
    c.db.expire_all()
    rows = c.versions(made["id"])
    assert [r.number for r in rows] == [1, 2]
    again = rows[0]
    assert (again.number, json.dumps(again.snapshot, sort_keys=True), again.reason, again.version) == kept
    assert rows[1].snapshot["total"] == "3540.00"
    assert c.detail(made["id"])["edit_count"] == 2


def test_an_edit_is_refused_after_a_payment(c):
    bill = make_bill(c.scene)
    make_payment(c.scene, D("100.00"), bill=bill)
    before = _stored(c, bill.id)
    body = error(c.edit(bill.id, version=bill.version, reason="Invented", lines=[c.line()]), 409,
                 "bill_not_editable")  # fmt: skip
    assert SECRET not in json.dumps(body)
    assert _stored(c, bill.id) == before and c.versions(bill.id) == []


def test_an_edit_is_refused_after_a_payment_even_when_it_was_refunded(c):
    bill = make_bill(c.scene)
    make_payment(c.scene, D("100.00"), bill=bill)
    make_refund(c.scene, bill, D("100.00"))
    error(
        c.edit(bill.id, version=bill.version, reason="Invented", lines=[c.line()]), 409, "bill_not_editable"
    )


def test_an_edit_without_the_right_is_403(c):
    made = c.procedure_bill()
    for headers in (c.user("doctor"),):
        body = {"version": made["version"], "reason": "Invented", "lines": [c.line()]}
        error(c.edit(made["id"], headers=headers, **body), 403, "forbidden")
    ok(c.edit(made["id"], headers=c.user("reception"), version=made["version"], reason="Invented",
              lines=[c.line(quantity="2")]))  # fmt: skip


@pytest.mark.parametrize("reason", [None, "", "   "])
def test_an_edit_without_a_reason_is_422_and_changes_nothing(c, reason):
    made = c.procedure_bill()
    before = _stored(c, made["id"])
    body: dict[str, Any] = {"version": made["version"], "lines": [c.line(quantity="2")]}
    if reason is not None:
        body["reason"] = reason
    answer = error(c.edit(made["id"], **body), 422, "required")
    assert answer["field"] == "reason"
    assert _stored(c, made["id"]) == before and c.versions(made["id"]) == []


def test_a_stale_or_missing_version_is_refused(c):
    made = c.procedure_bill()
    ok(c.edit(made["id"], version=made["version"], reason="Invented", lines=[c.line(quantity="2")]))
    before = _stored(c, made["id"])
    stale = c.edit(made["id"], version=made["version"], reason="Invented", lines=[c.line(quantity="3")])
    error(stale, 409, "stale_record")
    error(c.edit(made["id"], reason="Invented", lines=[c.line()]), 422, "version_required")
    assert _stored(c, made["id"]) == before and len(c.versions(made["id"])) == 1


def test_a_cancelled_bill_is_never_edited(c):
    made = c.procedure_bill()
    cancelled = ok(c.cancel(made["id"], version=made["version"], reason="Invented slip"))
    body = {"version": cancelled["version"], "reason": "Invented", "lines": [c.line()]}
    error(c.edit(made["id"], **body), 409, "bill_cancelled")


def test_an_edited_line_is_checked_like_a_new_one_naming_the_line(c):
    made = c.procedure_bill()
    before = _stored(c, made["id"])
    base = {"version": made["version"], "reason": "Invented"}
    answer = error(c.edit(made["id"], **base, lines=[c.line(), c.line(quantity=2.5)]), 422, "invalid_value")
    assert answer["field"] == "lines.1.quantity"
    answer = error(c.edit(made["id"], **base, lines=[c.line(bogus="x")]), 422, "validation_error")
    assert answer["field"] == "lines.0.bogus"
    error(c.edit(made["id"], **base, lines=[]), 422, "required")
    error(c.edit(made["id"], **base, lines=[c.line(journey_id=None)]), 422, "journey_required")
    assert _stored(c, made["id"]) == before and c.versions(made["id"]) == []


def test_a_repeated_edit_click_gives_one_version(c):
    made = c.procedure_bill()
    idem = key()
    body = {"version": made["version"], "reason": "Invented", "lines": [c.line(quantity="2")]}
    first = c.edit(made["id"], idem=idem, **body)
    again = c.edit(made["id"], idem=idem, **body)
    assert ok(first) == ok(again) and again.headers["Idempotent-Replay"] == "true"
    assert len(c.versions(made["id"])) == 1


# --- AC2 (AC-BIL-03): cancel -----------------------------------------------------------------------------


@pytest.mark.parametrize("reason", [None, "", "   "])
def test_a_cancel_without_a_reason_is_422_and_the_bill_unchanged(c, reason):
    made = c.procedure_bill()
    before = _stored(c, made["id"])
    body: dict[str, Any] = {"version": made["version"]}
    if reason is not None:
        body["reason"] = reason
    answer = error(c.cancel(made["id"], **body), 422, "required")
    assert answer["field"] == "reason"
    # The reason is checked before anything else: a wrong version or a closed day is not reached.
    error(c.cancel(made["id"], version=made["version"] + 7), 422, "required")
    make_close(c.scene)
    error(c.cancel(made["id"]), 422, "required")
    assert _stored(c, made["id"]) == before


def test_a_cancelled_bill_keeps_its_number_lines_and_payments_history_and_stays_listed(c):
    bill = make_bill(c.scene)
    make_payment(c.scene, D("500.00"), bill=bill)
    make_refund(c.scene, bill, D("500.00"))
    number, total = bill.bill_number, bill.total
    cancelled = ok(c.cancel(bill.id, version=bill.version, reason=SECRET))
    assert (cancelled["status"], cancelled["bill_number"], cancelled["balance"]) == (
        "cancelled",
        number,
        "0.00",
    )
    found = c.detail(bill.id)
    admin = c.db.get(AppUser, c.scene.world.users["admin"].id)
    assert (found["status"], found["bill_number"], found["cancel_reason"]) == ("cancelled", number, SECRET)
    assert found["cancelled_by"] == admin.full_name and found["cancelled_at"] is not None
    assert len(found["lines"]) == 1 and len(found["allocations"]) == 1 and len(found["refunds"]) == 1
    listed = ok(c.client.get(BILLS, params={"status": "cancelled"}, headers=c.admin))
    assert [row["id"] for row in listed["items"]] == [bill.id]
    assert c.ledger(bill.id)[-1] == ("bill_cancel", -total)
    error(c.cancel(bill.id, version=found["version"], reason="Invented again"), 409, "bill_cancelled")


def test_a_cancel_is_audited_with_the_reason_masked(c):
    made = c.procedure_bill()
    ok(c.cancel(made["id"], version=made["version"], reason=SECRET))
    events = c.db.scalars(
        select(AuditLog).where(
            AuditLog.table_name == "bill", AuditLog.record_id == str(made["id"]), AuditLog.action == "cancel"
        )
    ).all()
    assert len(events) == 1 and events[0].reason == MASK
    every = c.db.scalars(select(AuditLog).where(AuditLog.organisation_id == c.org)).all()
    text = json.dumps([[r.before, r.after, r.reason, r.description] for r in every], default=str)
    assert SECRET not in text


def _midnight_after(c: C, day: date) -> datetime:
    zone = ZoneInfo(patients.branch_zone(c.db, c.org, c.scene.branch.id))
    return datetime.combine(day + timedelta(days=1), time.min, zone).astimezone(UTC)


def test_a_cancel_after_the_same_day_window_on_the_branchs_calendar_is_refused(c, monkeypatch):
    day = c.scene.today()
    bill = make_bill(c.scene, bill_date=day)
    midnight = _midnight_after(c, day)
    monkeypatch.setattr(changes, "_now", lambda: midnight + timedelta(minutes=1))
    before = _stored(c, bill.id)
    error(c.cancel(bill.id, version=bill.version, reason="Invented late"), 409, "cancel_window_passed")
    assert _stored(c, bill.id) == before
    monkeypatch.setattr(changes, "_now", lambda: midnight - timedelta(minutes=1))
    assert ok(c.cancel(bill.id, version=bill.version, reason="Invented in time"))["status"] == "cancelled"


def test_a_bill_of_an_earlier_day_is_not_cancelled(c):
    bill = make_bill(c.scene, bill_date=c.scene.today() - timedelta(days=1))
    error(c.cancel(bill.id, version=bill.version, reason="Invented"), 409, "cancel_window_passed")


def test_a_cancel_without_the_right_is_403(c):
    made = c.procedure_bill()
    for role in ("reception", "doctor"):
        body = {"version": made["version"], "reason": "Invented"}
        error(c.cancel(made["id"], headers=c.user(role), **body), 403, "forbidden")
    ok(c.cancel(made["id"], headers=c.user("manager"), version=made["version"], reason="Invented"))


def test_a_cancel_with_a_payment_not_refunded_is_refused(c):
    bill = make_bill(c.scene)
    make_payment(c.scene, D("500.00"), bill=bill)
    make_refund(c.scene, bill, D("200.00"))
    before = _stored(c, bill.id)
    error(c.cancel(bill.id, version=bill.version, reason="Invented"), 409, "bill_has_payments")
    assert _stored(c, bill.id) == before
    make_refund(c.scene, bill, D("300.00"))
    assert ok(c.cancel(bill.id, version=bill.version, reason="Invented"))["status"] == "cancelled"


def test_an_unknown_cancel_window_raises_and_is_never_guessed(c, monkeypatch):
    bill = make_bill(c.scene)
    from app.modules.settings.service import get_setting as real

    def odd(key: str, **kw: Any) -> Any:
        return "next_week" if key == "billing.cancel_window" else real(key, **kw)

    monkeypatch.setattr(changes, "get_setting", odd, raising=False)
    with pytest.raises(ValueError, match="next_week"):
        c.cancel(bill.id, version=bill.version, reason="Invented")
    c.db.expire_all()
    assert c.db.get(Bill, bill.id).status == "unpaid"


def test_a_cancel_on_a_closed_day_is_refused(c):
    bill = make_bill(c.scene)
    make_close(c.scene)
    before = _stored(c, bill.id)
    error(c.cancel(bill.id, version=bill.version, reason="Invented"), 409, "day_closed")
    assert _stored(c, bill.id) == before


def test_a_cancel_with_a_stale_version_is_refused(c):
    made = c.procedure_bill()
    ok(c.edit(made["id"], version=made["version"], reason="Invented", lines=[c.line(quantity="2")]))
    error(c.cancel(made["id"], version=made["version"], reason="Invented"), 409, "stale_record")
    error(c.cancel(made["id"], reason="Invented"), 422, "version_required")


def test_a_repeated_cancel_click_gives_one_cancel(c):
    made = c.procedure_bill()
    idem = key()
    first = c.cancel(made["id"], idem=idem, version=made["version"], reason="Invented")
    again = c.cancel(made["id"], idem=idem, version=made["version"], reason="Invented")
    assert ok(first) == ok(again) and again.headers["Idempotent-Replay"] == "true"
    assert [k for k, _ in c.ledger(made["id"])] == ["bill", "bill_cancel"]


# --- AC4: activity types; a cancelled consultation bill frees the visit ------------------------------


def test_the_bill_edited_and_bill_cancelled_activity_types_show_the_rows(c):
    made = c.procedure_bill()
    edited = ok(c.edit(made["id"], version=made["version"], reason=SECRET, lines=[c.line(quantity="2")]))
    ok(c.cancel(made["id"], version=edited["version"], reason=SECRET))
    params = {"record_id": str(made["id"]), "page_size": 50}
    shown = ok(c.client.get(ACTIVITY, params={"type": "bill_edited", **params}, headers=c.admin))
    assert shown["total"] >= 1 and {r["table_name"] for r in shown["items"]} == {"bill"}
    assert any("total" in (r["after"] or {}) for r in shown["items"])
    gone = ok(c.client.get(ACTIVITY, params={"type": "bill_cancelled", **params}, headers=c.admin))
    assert gone["total"] == 1
    row = gone["items"][0]
    assert (row["table_name"], row["action"], row["reason"]) == ("bill", "cancel", MASK)
    assert SECRET not in json.dumps([shown, gone])


def test_a_cancelled_consultation_bill_lets_the_visit_be_billed_again(c):
    made = ok(c.consultation_bill(), 201)
    assert ok(c.consultation_bill(), 200)["id"] == made["id"]
    ok(c.cancel(made["id"], version=made["version"], reason="Invented wrong doctor"))
    again = ok(c.consultation_bill(), 201)
    assert again["id"] != made["id"] and again["bill_number"] != made["bill_number"]


# --- The preview of an edit (Verify R3) -------------------------------------------------------------------


def _preview(c: C, bill_id: int, *lines: dict[str, Any], headers=None, **body: Any) -> Any:
    return c.client.post(
        f"{BILLS}/{bill_id}/preview", json={"lines": list(lines), **body}, headers=headers or c.admin
    )


def _written(c: C, bill_id: int) -> tuple[Any, ...]:
    """What a preview must leave as it was."""
    counts = [
        c.db.scalar(select(func.count()).select_from(model))
        for model in (Bill, BillLine, BillVersion, PatientLedger, IdempotencyRequest, AuditLog)
    ]
    return (_stored(c, bill_id), counts)


def test_the_preview_of_an_edit_shows_what_the_save_stores_after_a_rate_change(c):
    """A manager (billing.edit, not billing.create) previews at the bill's own date, not today's rates."""
    earlier = c.scene.today() - timedelta(days=2)
    bill = make_bill(c.scene, [Line(rate=D("1500.00"))], bill_date=earlier)
    c.rate("2000.00", c.scene.today() - timedelta(days=1))
    manager = c.user("manager")
    line = c.line(quantity="2", discount_pct="12.5", comment="Invented side")
    before = _written(c, bill.id)
    shown = ok(_preview(c, bill.id, line, headers=manager))
    assert _written(c, bill.id) == before
    assert (shown["bill_date"], shown["lines"][0]["rate"]) == (earlier.isoformat(), "1500.00")
    assert shown["total"] == "3098.00"  # 3,000.00 less 375.00, with 18%: 3,097.50, half to even
    saved = ok(c.edit(bill.id, headers=manager, version=bill.version, reason="Invented fix", lines=[line]))
    stored = c.detail(bill.id)
    assert saved["total"] == shown["total"]
    assert {name: stored[name] for name in shown} == shown  # every amount, the words and the lines


def test_the_preview_of_an_edit_has_the_shape_of_the_new_bills_preview(c):
    made = c.procedure_bill()
    new = ok(
        c.client.post(
            f"{BILLS}/preview", json={"visit_id": c.scene.visit.id, "lines": [c.line()]}, headers=c.admin
        )
    )
    assert ok(_preview(c, made["id"], c.line(), payment_head_id=None)) == new
    error(_preview(c, made["id"], c.line(), visit_id=c.scene.visit.id), 422, "validation_error")
    assert error(_preview(c, made["id"]), 422, "required")["field"] == "lines"
    assert (
        error(_preview(c, made["id"], c.line(journey_id=None)), 422, "journey_required")["field"]
        == "lines.0.journey_id"
    )


def test_a_consultation_bills_edit_is_previewed_from_its_fee_lines(c):
    made = ok(c.consultation_bill(), 201)
    shown = ok(_preview(c, made["id"], {"item_kind": "consultation", "journey_id": c.journey().id}))
    assert shown["total"] == made["total"]
    assert [line["item_kind"] for line in shown["lines"]] == ["registration", "consultation"]


def test_the_preview_of_an_edit_is_refused_where_the_edit_is(c):
    paid, cancelled = make_bill(c.scene), make_bill(c.scene)
    make_payment(c.scene, D("10.00"), bill=paid)
    ok(c.cancel(cancelled.id, version=cancelled.version, reason="Invented"))
    loaded = make_bill(c.scene, origin=rules.MIGRATION)
    line = c.line()  # makes the journey, before anything is counted
    for bill, code in (
        (paid, "bill_not_editable"),
        (cancelled, "bill_cancelled"),
        (loaded, "bill_not_editable"),
    ):
        before = _written(c, bill.id)
        error(_preview(c, bill.id, line), 409, code)
        assert _written(c, bill.id) == before
        version = c.db.get(Bill, bill.id).version
        error(c.edit(bill.id, version=version, reason="Invented", lines=[line]), 409, code)


def test_the_preview_of_an_edit_needs_the_edit_right_and_a_bill_the_user_may_see(c, db):
    bill = make_bill(c.scene)
    name = f"inv.{uuid.uuid4().hex[:10]}"
    gen = Synthetic(db, seed=next(_SEEDS))
    role = gen.role(c.scene.world.organisation, "inv_creates", ["billing.view", "billing.create"])
    gen.user(c.scene.world.organisation, name, PASSWORD, roles=[role], branches=[c.scene.branch])
    error(_preview(c, bill.id, c.line(), headers=sign_in(c.client, name)), 403, "forbidden")
    there = make_bill(c.scene, visit=c.scene.new_visit(branch=c.scene.other_branch))
    other = make_scene(db, Synthetic(db, seed=3).world("ORGC", password=PASSWORD, branch_count=2))
    for unseen in (there.id, make_bill(other).id, 999_999_999):
        error(_preview(c, unseen, c.line()), 404, "not_found")


# --- Isolation --------------------------------------------------------------------------------------------


def test_another_branchs_or_organisations_bill_answers_not_found(c, db):
    there = make_bill(c.scene, visit=c.scene.new_visit(branch=c.scene.other_branch))
    other = make_scene(db, Synthetic(db, seed=3).world("ORGC", password=PASSWORD, branch_count=2))
    foreign = make_bill(other)
    for bill in (there, foreign):
        error(c.edit(bill.id, version=bill.version, reason="Invented", lines=[c.line()]), 404, "not_found")
        error(c.cancel(bill.id, version=bill.version, reason="Invented"), 404, "not_found")
    error(c.client.get(f"{BILLS}/{foreign.id}/versions/1", headers=c.admin), 404, "not_found")
    for bill in (there, foreign):
        db.expire(bill)
        assert (bill.status, bill.edit_count) == ("unpaid", 0)


# --- AC3: an edit racing a payment, two real sessions ----------------------------------------------------


@dataclass
class Committed:
    actor: Actor
    bill_id: int
    procedure_id: int
    version: int


@contextmanager
def _committed(engine) -> Iterator[Committed]:
    """An invented organisation with a branch, doctor, user, patient, today's visit and a procedure bill of
    1,180.00 (journeys off), committed (audit off); every row of it removed afterwards."""
    with own_session(engine) as setup:
        org_id: int | None = None
        try:
            code = "BC" + uuid.uuid4().hex[:6].upper()
            org = Organisation(code=code, name="Invented Change Race Clinic")
            setup.add(org)
            setup.flush()
            org_id = org.id
            branch = Branch(organisation_id=org.id, code=code + "1", name="Invented Race Desk", kind="clinic")
            doc = Doctor(organisation_id=org.id, name="Dr Invented Changer")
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
                mobile="+919000091902",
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
            body = ProcedureBillIn(
                visit_id=visit.id, lines=[ProcedureLineIn(procedure_master_id=procedure.id)]
            )
            made = bills.create_procedure(setup, actor, body)
            # The receipt series made here, by no user, so the clean-up can remove the user.
            next_number(setup, organisation_id=org.id, branch_id=branch.id, key="receipt")
            setup.commit()
            assert made["total"] == "1180.00"
            yield Committed(actor, made["id"], procedure.id, made["version"])
        finally:
            setup.rollback()
            if org_id is not None:
                for table in reversed(Base.metadata.sorted_tables):
                    if "organisation_id" in table.c:
                        setup.execute(delete(table).where(table.c.organisation_id == org_id))
                setup.execute(delete(Organisation).where(Organisation.id == org_id))
            setup.commit()


def _pay(session: Session, actor: Actor, bill_id: int, amount: Decimal) -> dict[str, Any]:
    """A payment applied to one bill under the billing lock order (day lock, patient, bill), standing in
    for T4's payment: what is applied is read from the bill afresh under its lock."""
    org, branch_id = actor.organisation_id, actor.active_branch_id
    assert branch_id is not None
    today = patients.branch_today(session, org, branch_id)
    daylock.hold(session, branch_id, today)
    daylock.ensure_open(session, actor, branch_id, today)
    patient_id = session.scalar(select(Bill.patient_id).where(Bill.id == bill_id))
    patients.lock_patients(session, actor, {int(patient_id or 0)})
    bill = access.bill_for_write(session, actor, bill_id)
    applied = min(amount, bill.total - (bill.allocated_amount - bill.refunded_amount))
    cash = session.scalar(select(PaymentMode).where(PaymentMode.organisation_id == org,
                                                    PaymentMode.system_code == "cash"))  # fmt: skip
    assert cash is not None
    payment = Payment(
        organisation_id=org,
        branch_id=branch_id,
        patient_id=bill.patient_id,
        receipt_number=next_number(session, organisation_id=org, branch_id=branch_id, key="receipt"),
        paid_at=datetime.now(UTC),
        paid_on=today,
        amount=amount,
        allocated_amount=applied,
    )
    session.add(payment)
    session.flush()
    session.add_all(
        [
            PaymentModeLine(organisation_id=org, branch_id=branch_id, payment_id=payment.id,
                            payment_mode_id=cash.id, amount=amount),
            PaymentAllocation(organisation_id=org, branch_id=branch_id, payment_id=payment.id,
                              bill_id=bill.id, amount=applied, allocated_on=today),
        ]
    )  # fmt: skip
    bill.allocated_amount += applied
    bill.status = rules.status_of(bill.total, bill.allocated_amount, bill.refunded_amount, False)
    ledger.post(session, actor, "payment", patient_id=bill.patient_id, branch_id=branch_id, entry_date=today,
                amount=amount, payment_id=payment.id)  # fmt: skip
    session.flush()
    return {"applied": applied}


def _edit_body(cm: Committed, quantity: str) -> changes.BillEditIn:
    return changes.BillEditIn(
        version=cm.version,
        reason="Invented race edit",
        lines=[{"procedure_master_id": cm.procedure_id, "quantity": quantity}],
    )


@dataclass(frozen=True)
class After:
    total: Decimal
    allocated: Decimal
    status: str
    edit_count: int
    version: int
    versions: int
    owed: Decimal


def _after(engine, cm: Committed) -> After:
    with own_session(engine) as check:
        bill = check.get(Bill, cm.bill_id)
        assert bill is not None
        versions = int(check.scalar(select(func.count()).where(BillVersion.bill_id == cm.bill_id)) or 0)
        owed = check.scalar(
            select(func.coalesce(func.sum(PatientLedger.amount), 0)).where(
                PatientLedger.patient_id == bill.patient_id
            )
        )
        return After(
            bill.total, bill.allocated_amount, bill.status, bill.edit_count, bill.version, versions, D(owed)
        )


def test_a_payment_that_locks_first_wins_and_the_edit_is_refused(engine):
    with _committed(engine) as cm:

        def pay(session: Session) -> dict[str, Any]:
            return _pay(session, cm.actor, cm.bill_id, D("500.00"))

        def edit(session: Session) -> dict[str, Any]:
            return changes.edit_bill(session, cm.actor, cm.bill_id, _edit_body(cm, "2"))

        first, second, waited, _ = race(engine, cm, pay, edit)
        assert (first, second, waited) == ("ok", "stale_record", True)
        after = _after(engine, cm)
        assert (after.total, after.allocated, after.status, after.edit_count) == (
            D("1180.00"), D("500.00"), "part_paid", 0,
        )  # fmt: skip
        assert after.versions == 0 and after.owed == after.total - after.allocated
        with own_session(engine) as late:
            late.info["actor"] = cm.actor
            fresh = changes.BillEditIn(
                version=after.version, reason="Invented", lines=_edit_body(cm, "2").lines
            )
            with pytest.raises(AppError) as refused:
                changes.edit_bill(late, cm.actor, cm.bill_id, fresh)
            assert refused.value.code == "bill_not_editable"


def test_an_edit_that_locks_first_wins_and_the_payment_sees_the_new_total(engine):
    with _committed(engine) as cm:

        def edit(session: Session) -> dict[str, Any]:
            return changes.edit_bill(session, cm.actor, cm.bill_id, _edit_body(cm, "2"))

        def pay(session: Session) -> dict[str, Any]:
            return _pay(session, cm.actor, cm.bill_id, D("2000.00"))

        first, second, waited, paid = race(engine, cm, edit, pay)
        assert (first, second, waited) == ("ok", "ok", True)
        assert paid["applied"] == D("2000.00")  # applied against 2,360.00, not the old 1,180.00
        after = _after(engine, cm)
        assert (after.total, after.allocated, after.status, after.edit_count) == (
            D("2360.00"), D("2000.00"), "part_paid", 1,
        )  # fmt: skip
        assert after.versions == 1 and after.owed == D("360.00")
