"""Isolation of the billing module (F-11-T8; task #103; PRD #95 req. 20, 21; tech spec #95 §Security
implications, §Contracts routes, §Testing T8; inv#2, inv#3, inv#5).

AC2: every billing route, read from the route table, has an organisation case and a branch case. Another
organisation's bill, payment, refund, expense, close, visit or patient, and one at a branch the user does not
hold, answer 404 on every route that names one; so does a document at the user's own branch whose patient is
registered at a branch the user does not hold (Product Owner decision 2026-12-21, "the patient's branch
decides"), and the day close counts its money without naming the patient. The routes that name nothing show
nothing of the other organisation or branch and write only at the user's own branch. Every route declares
exactly one access rule, a billing permission, and the route table has no DELETE. A route added to the module
without a case here fails the coverage test. Every name, number and amount is invented (inv#8).
"""

import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from sqlalchemy import func, select

from app.core.permissions import ACCESS_ATTR
from app.devdata.synthetic import Synthetic
from app.main import create_app
from app.modules.billing.models import Bill, BillVersion, DayClose, DocumentPrint, Expense
from app.modules.org.models import Branch
from app.modules.patients.models import Patient, Visit
from app.modules.settings.numbering import ensure_series
from tests.appointments_support import error, ok, patient
from tests.billing_factory import (
    BillingScene,
    Line,
    make_bill,
    make_close,
    make_expense,
    make_payment,
    make_refund,
    make_scene,
)
from tests.conftest import PASSWORD, sign_in

D = Decimal
API = "/api/v1"
BRANCH_HEADER = "X-Branch-Id"
DAY = timedelta(days=1)


def _billing_routes() -> dict[tuple[str, str], APIRoute]:
    found: dict[tuple[str, str], APIRoute] = {}
    for ctx in iter_route_contexts(create_app().routes):
        route = ctx.original_route
        if isinstance(route, APIRoute) and route.endpoint.__module__.startswith("app.modules.billing."):
            for method in route.methods:
                found[(method, ctx.path.removeprefix(API))] = route
    return found


ROUTE_TABLE = _billing_routes()
ROUTES = set(ROUTE_TABLE)

# The routes that name a record of the other organisation or branch: 404.
NAMING = {
    ("POST", "/billing/bills/consultation"),  # names the visit
    ("POST", "/billing/bills/preview"),
    ("POST", "/billing/bills/procedure"),
    ("GET", "/billing/bills/{bill_id}"),
    ("GET", "/billing/bills/{bill_id}/versions/{number}"),
    ("PUT", "/billing/bills/{bill_id}"),
    ("POST", "/billing/bills/{bill_id}/preview"),
    ("POST", "/billing/bills/{bill_id}/cancel"),
    ("POST", "/billing/bills/{bill_id}/refunds"),
    ("POST", "/billing/payments"),  # names the patient and the bill
    ("POST", "/billing/payments/{payment_id}/allocations"),
    ("GET", "/billing/payments/{payment_id}"),
    ("GET", "/billing/patients/{patient_id}/history"),
    ("POST", "/billing/prints"),  # every kind
    ("PUT", "/billing/expenses/{expense_id}"),
    ("POST", "/billing/expenses/{expense_id}/deactivate"),
    ("POST", "/billing/day-close/{close_id}/reopen"),
}
# The routes that name nothing: they show nothing of the other organisation or branch.
LISTING = {
    ("GET", "/billing/options"),
    ("GET", "/billing/visits"),
    ("GET", "/billing/bills"),
    ("GET", "/billing/outstanding"),
    ("GET", "/billing/payments"),
    ("GET", "/billing/day-close"),
}
# The routes that write at the user's own active branch only.
OWN_BRANCH_WRITES = {("POST", "/billing/expenses"), ("POST", "/billing/day-close")}
PRINT_KINDS = (
    "consultation_bill",
    "procedure_bill",
    "consolidated_bill",
    "receipt",
    "refund_note",
    "day_close",
)


def test_the_route_table_is_covered_by_the_cases_of_this_file():
    covered = NAMING | LISTING | OWN_BRANCH_WRITES
    assert len(ROUTES) >= 25, sorted(ROUTES)
    assert covered == ROUTES, sorted(ROUTES ^ covered)


def _rules(dependant: Any) -> list[tuple[str, Any]]:
    found = []
    for dep in dependant.dependencies:
        rule = getattr(dep.call, ACCESS_ATTR, None)
        if rule:
            found.append(rule)
        found.extend(_rules(dep))
    return found


def test_every_billing_route_declares_one_billing_permission_and_none_deletes():
    for (method, path), route in sorted(ROUTE_TABLE.items()):
        rules = set(_rules(route.dependant))
        assert len(rules) == 1, (method, path, rules)
        ((kind, code),) = rules
        assert kind == "permission" and code.startswith("billing."), (method, path, rules)
    assert not {m for m, _ in ROUTES} - {"GET", "POST", "PUT"}, sorted(ROUTES)
    assert "DELETE" not in {m for m, _ in ROUTES}


# --- The records of branch A2 -------------------------------------------------------------------------


@dataclass
class There:
    """Every kind of billing record at one branch (``there``: the organisation's second branch, of a
    patient registered there; ``here``: the user's own branch, of a patient registered at the second)."""

    scene: BillingScene
    patient_id: int
    visit_id: int
    consultation_id: int
    procedure_id: int
    payment_id: int
    refund_id: int
    expense_id: int
    close_id: int
    branch_id: int  # where the records are

    def naming_calls(self) -> list[tuple[str, str, Any]]:
        s = self.scene
        cash = s.cash.id
        line = {"procedure_master_id": s.procedure.id}
        bodies: dict[tuple[str, str], list[Any]] = {
            ("POST", "/billing/bills/consultation"): [{"visit_id": self.visit_id}],
            ("POST", "/billing/bills/preview"): [{"visit_id": self.visit_id, "lines": [line]}],
            ("POST", "/billing/bills/procedure"): [{"visit_id": self.visit_id, "lines": [line]}],
            ("POST", "/billing/bills/{bill_id}/preview"): [{"lines": [line]}],
            ("PUT", "/billing/bills/{bill_id}"): [{"version": 1, "reason": "Invented", "lines": [line]}],
            ("POST", "/billing/bills/{bill_id}/cancel"): [{"version": 1, "reason": "Invented"}],
            ("POST", "/billing/bills/{bill_id}/refunds"): [
                {"amount": "1.00", "payment_mode_id": cash, "reason": "Invented"}
            ],
            ("POST", "/billing/payments"): [
                {
                    "patient_id": self.patient_id,
                    "modes": [{"payment_mode_id": cash, "amount": "1.00"}],
                    "allocations": [{"bill_id": self.procedure_id, "amount": "1.00"}],
                }
            ],
            ("POST", "/billing/payments/{payment_id}/allocations"): [
                {"version": 1, "allocations": [{"bill_id": self.procedure_id, "amount": "1.00"}]}
            ],
            ("POST", "/billing/prints"): [
                {"kind": kind, "id": self.document(kind), "purpose": purpose}
                for kind in PRINT_KINDS
                for purpose in ("print", "download")
            ],
            ("PUT", "/billing/expenses/{expense_id}"): [{"version": 1, "amount": "1.00"}],
            ("POST", "/billing/expenses/{expense_id}/deactivate"): [{"version": 1, "reason": "Invented"}],
            ("POST", "/billing/day-close/{close_id}/reopen"): [{"version": 1, "reason": "Invented"}],
        }
        calls = []
        for method, path in sorted(NAMING):
            url = (
                path.replace("{bill_id}", str(self.procedure_id))
                .replace("{number}", "1")
                .replace("{payment_id}", str(self.payment_id))
                .replace("{patient_id}", str(self.patient_id))
                .replace("{expense_id}", str(self.expense_id))
                .replace("{close_id}", str(self.close_id))
            )
            for body in bodies.get((method, path), [None]):
                calls.append((method, API + url, body))
        # The edit and cancel of the unpaid consultation bill too.
        for method, path in (
            ("PUT", "/billing/bills/{bill_id}"),
            ("POST", "/billing/bills/{bill_id}/cancel"),
        ):
            url = API + path.replace("{bill_id}", str(self.consultation_id))
            calls.append((method, url, bodies[(method, path)][0]))
        assert {(m, u.split("?")[0]) for m, u, _ in calls} and len(calls) >= len(NAMING) + 11
        return calls

    def document(self, kind: str) -> int:
        return {
            "consultation_bill": self.consultation_id,
            "procedure_bill": self.procedure_id,
            "consolidated_bill": self.visit_id,
            "receipt": self.payment_id,
            "refund_note": self.refund_id,
            "day_close": self.close_id,
        }[kind]


@pytest.fixture
def there(db, world) -> There:
    scene = make_scene(db, world)
    a2 = scene.other_branch
    ensure_series(db, organisation_id=scene.org, branch_id=a2.id, key="receipt")
    return _records(scene, at=a2, registered=a2)


def _records(scene: BillingScene, *, at: Branch, registered: Branch, close_day: date | None = None) -> There:
    """One record of each kind at the branch ``at``, of a patient registered at ``registered``."""
    db = scene.db
    who = patient(db, registered, "INVPA2001", "Invented Branch Payer", "+919711100001")
    visit = scene.new_visit(who, branch=at, consultation_fee_due=D("500.00"))
    consultation = make_bill(
        scene, [Line(rate=D("500.00"), item_kind="consultation")], kind="consultation", visit=visit
    )
    procedure = make_bill(scene, visit=visit)
    paid = make_payment(scene, D("2000.00"), bill=procedure)
    refund = make_refund(scene, procedure, D("100.00"))
    db.add(
        BillVersion(
            organisation_id=scene.org,
            branch_id=at.id,
            bill_id=procedure.id,
            number=1,
            snapshot={"total": "1.00"},
            reason="Invented earlier version",
        )
    )
    spent = make_expense(scene, D("30.00"))
    spent.branch_id = at.id
    closed = make_close(scene, day=close_day)
    closed.branch_id = at.id
    db.flush()
    return There(
        scene, who.id, visit.id, consultation.id, procedure.id, paid.id, refund.id, spent.id, closed.id, at.id
    )


def _a1_only(db, world, scene: BillingScene) -> str:
    """A user holding every billing right (the administrator role) at branch A1 only."""
    name = f"inv.a1.{uuid.uuid4().hex[:8]}"
    Synthetic(db, seed=1031).user(
        world.organisation, name, PASSWORD, roles=[world.roles["admin"]], branches=[scene.branch]
    )
    return name


def _not_found_everywhere(client, headers: dict[str, str], calls: list[tuple[str, str, Any]]) -> None:
    for method, url, body in calls:
        r = client.request(method, url, json=body, headers={**headers, "Idempotency-Key": uuid.uuid4().hex})
        assert r.status_code == 404, (method, url, body, r.status_code, r.text)
        assert r.json()["error"]["code"] == "not_found", (method, url, r.text)


def _state(db, there: There) -> tuple[Any, ...]:
    """What the naming calls must leave as it was."""
    db.expire_all()
    bills = tuple(
        (b.status, b.version, b.allocated_amount, b.refunded_amount)
        for b in db.scalars(select(Bill).where(Bill.branch_id == there.branch_id).order_by(Bill.id))
    )
    expense = db.get(Expense, there.expense_id)
    close = db.get(DayClose, there.close_id)
    prints = db.scalar(select(func.count()).select_from(DocumentPrint))
    return bills, (expense.amount, expense.is_active, expense.version), (close.status, close.version), prints


def _listing_shows_nothing_of_there(client, headers: dict[str, str], there: There) -> None:
    get = lambda url, **p: ok(client.get(API + url, params=p, headers=headers))  # noqa: E731
    ours = {there.consultation_id, there.procedure_id}
    options = get("/billing/options")
    assert options["branch_id"] != there.scene.other_branch.id
    assert there.visit_id not in {v["id"] for v in get("/billing/visits")["items"]}
    assert not ours & {b["id"] for b in get("/billing/bills")["items"]}
    assert not ours & {b["id"] for b in get("/billing/bills", tab="today")["items"]}
    outstanding = get("/billing/outstanding")
    assert not ours & {b["id"] for b in outstanding["items"]}
    assert there.patient_id not in {o["patient_id"] for o in outstanding["on_account"]}
    assert there.payment_id not in {p["id"] for p in get("/billing/payments")["items"]}
    day = get("/billing/day-close")
    assert (day["collected"], day["refunded"], day["expenses"], day["close"], day["transactions"]) == (
        "0.00",
        "0.00",
        "0.00",
        None,
        [],
    )
    assert day["branch_id"] != there.scene.other_branch.id


def _own_branch_writes_touch_nothing_there(
    client, headers: dict[str, str], there: There, own_head: bool
) -> None:
    s = there.scene
    body = {"expense_head_id": s.expense_head.id, "amount": "5.00", "payment_mode_id": s.cash.id}
    r = client.post(
        f"{API}/billing/expenses", json=body, headers={**headers, "Idempotency-Key": uuid.uuid4().hex}
    )
    if own_head:  # the heads and modes are the organisation's: the expense lands at the user's own branch
        assert ok(r, 201)["spent_on"]
        assert s.db.get(Expense, r.json()["id"]).branch_id == s.branch.id
    else:  # another organisation's head is not on the list
        assert error(r, 422, "invalid_value")["field"] == "expense_head_id"
    closing = {
        "date": s.today().isoformat(),
        "opening_cash": "0.00",
        "counted_cash": "0.00",
        "difference_reason": "Invented",
    }
    r = client.post(
        f"{API}/billing/day-close", json=closing, headers={**headers, "Idempotency-Key": uuid.uuid4().hex}
    )
    made = ok(r, 201)
    assert made["id"] != there.close_id
    s.db.expire_all()
    assert s.db.get(DayClose, made["id"]).branch_id != s.other_branch.id


# --- The organisation case ----------------------------------------------------------------------------


def test_another_organisations_records_answer_not_found_on_every_route_that_names_one(
    client, db, there, other_world
):
    stranger = sign_in(client, other_world.users["admin"].username)
    before = _state(db, there)
    _not_found_everywhere(client, stranger, there.naming_calls())
    assert _state(db, there) == before
    _listing_shows_nothing_of_there(client, stranger, there)
    options = ok(client.get(f"{API}/billing/options", headers=stranger))
    assert there.scene.card.id not in {m["id"] for m in options["payment_modes"]}
    assert there.scene.expense_head.id not in {h["id"] for h in options["expense_heads"]}
    _own_branch_writes_touch_nothing_there(client, stranger, there, own_head=False)
    assert _state(db, there)[:3] == before[:3]


# --- The branch case ----------------------------------------------------------------------------------


def test_a_branch_the_user_does_not_hold_answers_not_found_on_every_route_that_names_a_record(
    client, db, world, there
):
    name = _a1_only(db, world, there.scene)
    a1_only = sign_in(client, name)
    before = _state(db, there)
    _not_found_everywhere(client, a1_only, there.naming_calls())
    assert _state(db, there) == before
    _listing_shows_nothing_of_there(client, a1_only, there)
    # Asking for branch A2 is refused outright.
    on_a2 = {**a1_only, BRANCH_HEADER: str(there.scene.other_branch.id)}
    error(client.get(f"{API}/billing/day-close", headers=on_a2), 403, "branch_forbidden")
    _own_branch_writes_touch_nothing_there(client, a1_only, there, own_head=True)
    assert _state(db, there)[:3] == before[:3]


def test_the_same_records_answer_a_user_holding_branch_a2(client, db, world, there):
    """The positive control: the 404s above are the scoping, not wrong addresses."""
    admin = sign_in(client, world.users["admin"].username)
    for method, url, body in there.naming_calls():
        if method == "GET" or url.endswith("/billing/prints"):
            r = client.request(method, url, json=body, headers=admin)
            assert r.status_code == 200, (method, url, body, r.text)
    a2 = {**admin, BRANCH_HEADER: str(there.scene.other_branch.id)}
    day = ok(client.get(f"{API}/billing/day-close", headers=a2))
    assert day["close"]["id"] == there.close_id
    assert there.procedure_id in {
        b["id"] for b in ok(client.get(f"{API}/billing/outstanding", headers=admin))["items"]
    }


# --- The patient's branch decides (Product Owner decision 2026-12-21; Verify R2) -----------------------


# The routes that name or list no patient's record: the options, the expenses and the day close itself.
NO_PATIENT = OWN_BRANCH_WRITES | {
    ("GET", "/billing/options"),
    ("PUT", "/billing/expenses/{expense_id}"),
    ("POST", "/billing/expenses/{expense_id}/deactivate"),
    ("POST", "/billing/day-close/{close_id}/reopen"),
}
# Everything else hides a patient registered at a branch the user does not hold: 404, or left out of a list.
PATIENT_NAMING = NAMING - NO_PATIENT
PATIENT_LISTING = LISTING - NO_PATIENT


@pytest.fixture
def here(db, world) -> There:
    """Billing records at branch A1 of a patient registered at A2, today still open."""
    scene = make_scene(db, world)
    return _records(scene, at=scene.branch, registered=scene.other_branch, close_day=scene.today() - DAY)


def _patient_calls(here: There) -> list[tuple[str, str, Any]]:
    """The naming calls about a patient's record: not the expenses, nor the day close and its print."""
    kept = [
        (method, url, body)
        for method, url, body in here.naming_calls()
        if "/expenses/" not in url
        and "/day-close/" not in url
        and not (url.endswith("/billing/prints") and body["kind"] == "day_close")
    ]
    assert len(kept) == len(here.naming_calls()) - 5
    return kept


def test_every_route_about_a_patients_record_is_in_the_matrix():
    assert PATIENT_NAMING | PATIENT_LISTING | NO_PATIENT == ROUTES
    assert len(PATIENT_NAMING) == 14 and len(PATIENT_LISTING) == 5


def test_a_document_here_of_a_patient_registered_elsewhere_is_not_found_and_is_listed_nowhere(
    client, db, world, here
):
    who = sign_in(client, _a1_only(db, world, here.scene))
    before = _state(db, here)
    _not_found_everywhere(client, who, _patient_calls(here))
    assert _state(db, here) == before
    get = lambda url, **p: ok(client.get(API + url, params=p, headers=who))  # noqa: E731
    visit_number = db.get(Visit, here.visit_id).visit_number
    for listed in (
        get("/billing/visits"),
        get("/billing/visits", q=visit_number),
        get("/billing/bills"),
        get("/billing/bills", tab="today"),
        get("/billing/bills", patient_id=here.patient_id),
        get("/billing/payments"),
        get("/billing/payments", patient_id=here.patient_id),
        get("/billing/outstanding"),
        get("/billing/outstanding", patient_id=here.patient_id),
    ):
        # The scene's own visit is of a patient registered here; nothing else is listed or counted.
        shown = [i["id"] for i in listed["items"]]
        assert shown in ([], [here.scene.visit.id]) and listed["total"] == len(shown), listed
        assert listed.get("on_account", []) == []


def test_a_payment_of_a_patient_here_never_reaches_a_bill_of_one_registered_elsewhere(
    client, db, world, here
):
    who = sign_in(client, _a1_only(db, world, here.scene))
    before = _state(db, here)
    body = {
        "patient_id": here.scene.patient.id,
        "modes": [{"payment_mode_id": here.scene.cash.id, "amount": "1.00"}],
        "allocations": [{"bill_id": here.procedure_id, "amount": "1.00"}],
    }
    _not_found_everywhere(client, who, [("POST", f"{API}/billing/payments", body)])
    assert _state(db, here) == before


def test_the_day_counts_the_money_of_a_patient_registered_elsewhere_without_naming_them(
    client, db, world, here
):
    """The cash in the drawer is real: every sum holds it. The row keeps its number, modes and amount."""
    cancelled = make_bill(here.scene, visit=db.get(Visit, here.visit_id))
    admin = sign_in(client, world.users["admin"].username)
    ok(
        client.post(
            f"{API}/billing/bills/{cancelled.id}/cancel",
            json={"version": cancelled.version, "reason": "Invented"},
            headers={**admin, "Idempotency-Key": uuid.uuid4().hex},
        )
    )
    make_payment(here.scene, D("70.00"))  # of the patient registered here
    who = sign_in(client, _a1_only(db, world, here.scene))
    url = f"{API}/billing/day-close"
    r = client.get(url, headers=who)
    seen, whole = ok(r), ok(client.get(url, headers=admin))
    figures = ("collected", "refunded", "expenses", "by_mode", "expected_cash")
    assert [seen[f] for f in figures] == [whole[f] for f in figures]
    assert (seen["collected"], seen["refunded"]) == ("2070.00", "100.00")
    theirs = db.get(Patient, here.patient_id)
    assert theirs.full_name not in r.text and theirs.patient_number not in r.text
    hidden = {("payment", here.payment_id), ("refund", here.refund_id), ("cancel", cancelled.id)}
    for row, full in zip(seen["transactions"], whole["transactions"], strict=True):
        if (row["kind"], row["id"]) in hidden:
            hidden.remove((row["kind"], row["id"]))
            assert row["patient"] is None and full["patient"]["id"] == here.patient_id
            assert {**row, "patient": None} == {**full, "patient": None}
            assert row["number"] or row["bill_number"]
        else:
            assert row == full
    assert not hidden
    assert here.scene.patient.id in {t["patient"]["id"] for t in seen["transactions"] if t["patient"]}


def test_the_same_documents_answer_a_user_holding_the_patients_branch_too(client, db, world, here):
    """The positive control: holding both branches opens every route the case above refuses."""
    name = f"inv.both.{uuid.uuid4().hex[:8]}"
    Synthetic(db, seed=1033).user(
        world.organisation, name, PASSWORD, roles=[world.roles["admin"]], branches=world.branches
    )
    both = {**sign_in(client, name), BRANCH_HEADER: str(here.scene.branch.id)}
    for method, url, body in _patient_calls(here):
        r = client.request(method, url, json=body, headers={**both, "Idempotency-Key": uuid.uuid4().hex})
        # A write may meet its own rule (a bill with a payment is not edited); it is never "not found".
        assert r.status_code in (200, 201, 409, 422), (method, url, body, r.status_code, r.text)
        if method == "GET" or url.endswith("/billing/prints"):
            assert r.status_code == 200, (method, url, body, r.text)
    get = lambda url, **p: {i["id"] for i in ok(client.get(API + url, params=p, headers=both))["items"]}  # noqa: E731
    assert here.visit_id in get("/billing/visits")
    assert {here.consultation_id, here.procedure_id} <= get("/billing/bills", patient_id=here.patient_id)
    assert here.payment_id in get("/billing/payments", patient_id=here.patient_id)
    assert here.procedure_id in get("/billing/outstanding", patient_id=here.patient_id)
