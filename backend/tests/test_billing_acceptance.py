"""Acceptance of F-11 end to end through the API (F-11-T8; task #103; PRD #95 all requirements; AC-BIL-01 to
AC-BIL-05; REQ-BIL-001 to 006, REQ-PRT-002 to 008; tech spec #95 §Testing T8).

AC1: AC-BIL-01 (2,500.50 and 2,501.50 to the rupee, half to even, with the round-off), AC-BIL-02 (a part
payment, then settled on a later day), AC-BIL-03 (a cancel without a reason refused, the cancelled bill kept
and listed), AC-BIL-04 (every print's §10.1 blocks in order, for all six prints), AC-BIL-05 (the revenue split
by journey from the stored lines). AC4: after bills, an edit, a cancel, payments, on-account money and a
refund, the patient ledger reconciles with the outstanding list and the on-account balance to the paisa, and
no stored idempotent answer holds a float. Handed over by the T5 review (F1): a migrated bill is never edited.
Every name, number and amount is invented (inv#8).
"""

from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import func, select, update

from app.modules.auth.models import IdempotencyRequest
from app.modules.billing import rules
from app.modules.billing.models import Bill, BillLine, BillVersion, Payment, PaymentAllocation
from app.modules.journeys.models import TreatmentJourney
from app.modules.patients.models import PatientLedger
from tests import test_billing_bills
from tests.appointments_support import error, ok
from tests.billing_factory import Line, make_bill
from tests.test_billing_bills import API, BILLS, B

D = Decimal
PAYMENTS = f"{API}/payments"
PRINTS = f"{API}/prints"
b = test_billing_bills.b  # the billing scene with the routes (fixture)


def _pay(b: B, modes: list[tuple[Any, str]], allocations: list[tuple[int, str]] = (), **more: Any) -> Any:  # type: ignore[assignment]
    body = {
        "patient_id": b.scene.patient.id,
        "modes": [
            {
                "payment_mode_id": mode.id,
                "amount": amount,
                **({"reference": "4321"} if mode.needs_reference else {}),
            }
            for mode, amount in modes
        ],
        "allocations": [{"bill_id": bill_id, "amount": amount} for bill_id, amount in allocations],
        **more,
    }
    return b.post(PAYMENTS, body)


def _print(b: B, kind: str, document_id: int) -> dict[str, Any]:
    r = b.client.post(PRINTS, json={"kind": kind, "id": document_id, "purpose": "print"}, headers=b.admin)
    return ok(r)


def _in_order(data: dict[str, Any], blocks: list[str]) -> None:
    """Every block is present and the blocks come in the §10.1 order."""
    keys = list(data)
    missing = [block for block in blocks if block not in keys]
    assert not missing, missing
    assert [keys.index(block) for block in blocks] == sorted(keys.index(block) for block in blocks), keys


def _has(block: dict[str, Any], fields: list[str]) -> None:
    missing = [field for field in fields if field not in block]
    assert not missing, (missing, sorted(block))


def _journey(b: B, treatment_name: str) -> TreatmentJourney:
    treatment = b.new_procedure(treatment_name)
    row = TreatmentJourney(
        organisation_id=b.org,
        branch_id=b.scene.branch.id,
        patient_id=b.scene.patient.id,
        treatment_category_id=b.category.id,
        treatment_id=treatment.id,
        doctor_id=b.scene.doctor_id,
        start_date=b.scene.today(),
        status="active",
        origin="patient",
    )
    b.db.add(row)
    b.db.flush()
    return row


# --- AC-BIL-01: rounding ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("rate", "total", "round_off", "words"),
    [
        ("2500.50", "2500.00", "-0.50", "Rupees Two Thousand Five Hundred Only"),
        ("2501.50", "2502.00", "0.50", "Rupees Two Thousand Five Hundred Two Only"),
    ],
)
def test_ac_bil_01_the_total_rounds_to_the_rupee_half_to_even_with_the_round_off(
    b, rate, total, round_off, words
):
    nil = b.tax("Invented Nil Rated", "0", "0")
    care = b.new_procedure("Invented Round Care", rate, tax_rate_id=nil.id)
    made = ok(b.procedure(b.line(procedure_master_id=care.id)), 201)
    assert (made["net"], made["round_off"], made["total"]) == (rate, round_off, total)
    stored = b.db.get(Bill, made["id"])
    assert (stored.net, stored.round_off, stored.total) == (D(rate), D(round_off), D(total))
    assert stored.total == stored.net + stored.round_off
    data = _print(b, "procedure_bill", made["id"])
    assert (data["totals"]["net"], data["totals"]["round_off"], data["totals"]["total"]) == (
        rate,
        round_off,
        total,
    )
    assert data["total_in_words"] == words
    # The rounded total is what is owed: paying exactly it settles the bill.
    paid = ok(_pay(b, [(b.scene.cash, total)], [(made["id"], total)]), 201)
    assert (paid["bills"][0]["status"], paid["bills"][0]["balance"]) == ("paid", "0.00")


# --- AC-BIL-02: part payment, settled on a later day -------------------------------------------------


def test_ac_bil_02_a_part_paid_bill_is_outstanding_and_settled_on_a_later_day(b):
    made = ok(b.procedure(b.line()), 201)  # 1,500.00 at 9% + 9%: 1,770.00
    part = ok(_pay(b, [(b.scene.cash, "770.00")], [(made["id"], "770.00")]), 201)
    assert (part["bills"][0]["status"], part["bills"][0]["balance"]) == ("part_paid", "1000.00")
    # The bill and the part payment were made yesterday.
    yesterday = b.scene.today() - timedelta(days=1)
    b.db.execute(update(Bill).where(Bill.id == made["id"]).values(bill_date=yesterday))
    b.db.execute(update(Payment).where(Payment.id == part["id"]).values(paid_on=yesterday))
    b.db.execute(
        update(PaymentAllocation)
        .where(PaymentAllocation.payment_id == part["id"])
        .values(allocated_on=yesterday)
    )
    b.db.expire_all()
    listed = ok(b.get(f"{API}/outstanding", **{"from": yesterday.isoformat(), "to": yesterday.isoformat()}))
    [row] = [i for i in listed["items"] if i["id"] == made["id"]]
    assert (row["status"], row["received"], row["balance"], row["bill_date"]) == (
        "part_paid",
        "770.00",
        "1000.00",
        yesterday.isoformat(),
    )
    settled = ok(_pay(b, [(b.scene.card, "1000.00")], [(made["id"], "1000.00")]), 201)
    assert settled["paid_on"] == b.scene.today().isoformat()
    assert (settled["bills"][0]["status"], settled["bills"][0]["balance"]) == ("paid", "0.00")
    assert made["id"] not in {i["id"] for i in ok(b.get(f"{API}/outstanding"))["items"]}
    detail = b.detail(made["id"])
    assert [a["allocated_on"] for a in detail["allocations"]] == [
        yesterday.isoformat(),
        b.scene.today().isoformat(),
    ]
    assert detail["settled_by"] and detail["status"] == "paid"


# --- AC-BIL-03: cancel needs a reason; the cancelled bill stays -------------------------------------


def test_ac_bil_03_a_cancel_without_a_reason_is_refused_and_the_cancelled_bill_stays_listed(b):
    made = ok(b.procedure(b.line()), 201)
    url = f"{BILLS}/{made['id']}/cancel"
    for reason in (None, "", "   "):
        body = {"version": made["version"]} | ({} if reason is None else {"reason": reason})
        assert error(b.post(url, body), 422, "required")["field"] == "reason"
    b.db.expire_all()
    assert (b.db.get(Bill, made["id"]).status, b.db.get(Bill, made["id"]).version) == (
        "unpaid",
        made["version"],
    )
    cancelled = ok(b.post(url, {"version": made["version"], "reason": "Invented wrong procedure"}))
    assert cancelled["status"] == "cancelled" and cancelled["bill_number"] == made["bill_number"]
    listed = ok(b.get(BILLS, status="cancelled"))
    assert [(i["id"], i["bill_number"], i["status"]) for i in listed["items"]] == [
        (made["id"], made["bill_number"], "cancelled")
    ]
    assert made["id"] in {i["id"] for i in ok(b.get(BILLS))["items"]}
    detail = b.detail(made["id"])
    assert (detail["cancel_reason"], len(detail["lines"]), detail["total"]) == (
        "Invented wrong procedure",
        1,
        made["total"],
    )
    data = _print(b, "procedure_bill", made["id"])
    assert data["marks"]["cancelled"] == {
        "reason": "Invented wrong procedure",
        "date": b.scene.today().isoformat(),
    }


# --- AC-BIL-04: every print's blocks in order --------------------------------------------------------


def test_ac_bil_04_every_print_shows_its_blocks_in_the_order_of_section_10_1(b, set_setting):
    set_setting("print.declaration_text", "Invented declaration.", organisation_id=b.org)
    set_setting("print.terms_text", "Invented terms.", organisation_id=b.org)
    consultation = ok(b.consultation(), 201)
    procedure = ok(b.procedure(b.line(discount_pct="10", comment="Invented left cheek")), 201)
    paid = ok(
        _pay(
            b,
            [(b.scene.cash, "500.00"), (b.scene.card, "1000.00")],
            [(consultation["id"], consultation["total"]), (procedure["id"], "800.00")],
        ),
        201,
    )
    refund = ok(
        b.post(
            f"{BILLS}/{procedure['id']}/refunds",
            {"amount": "50.00", "payment_mode_id": b.scene.cash.id, "reason": "Invented"},
        ),
        201,
    )
    closed = ok(
        b.post(
            f"{API}/day-close",
            {
                "date": b.scene.today().isoformat(),
                "opening_cash": "0.00",
                "counted_cash": "0.00",
                "difference_reason": "Invented",
            },
        ),
        201,
    )

    header = ["name", "header_lines", "address", "phone", "gstin", "logo_url"]
    patient = ["patient_number", "full_name", "age", "gender", "address", "mobile"]
    footer = ["declaration", "terms", "computer_generated"]
    people = ["prepared_by", "billed_by", "settled_by"]

    # §10.1.1: title, patient, visit, charges, tax, total, payment, footer; added SAC, round-off, balance due.
    data = _print(b, "consultation_bill", consultation["id"])
    _in_order(
        data,
        [
            "title",
            "header",
            "patient",
            "visit",
            "bill",
            "lines",
            "totals",
            "total_in_words",
            "payment",
            "footer",
        ],
    )
    assert data["title"] == "OP / CONSULTATION BILL"
    _has(data["header"], header)
    _has(data["patient"], patient)
    _has(data["visit"], ["visit_number", "date", "department", "doctor", "visit_type"])
    _has(data["bill"], ["bill_number", "bill_date"])
    assert [line["item_kind"] for line in data["lines"]] == ["registration", "consultation"]
    for line in data["lines"]:
        _has(line, ["name", "hsn_sac", "cgst_pct", "cgst", "sgst_pct", "sgst", "gst_amount", "amount"])
    _has(data["totals"], ["cgst", "sgst", "total_gst", "cess", "round_off", "total", "tax_rows"])
    _has(data["payment"], ["status", "payments", "received", "balance_due"])
    assert [m["mode"] for m in data["payment"]["payments"][0]["modes"]] == ["Cash", "Invented Card"]
    _has(data["footer"], [*footer, *people])
    assert "next_appointment" in data

    # §10.1.2: patient (with the bill and GSTIN), lines, totals, footer; added journey, corporate, payments.
    data = _print(b, "procedure_bill", procedure["id"])
    _in_order(
        data,
        [
            "title",
            "header",
            "patient",
            "visit",
            "bill",
            "lines",
            "totals",
            "total_in_words",
            "payment",
            "footer",
        ],
    )
    (line,) = data["lines"]
    _has(
        line,
        [
            "no",
            "name",
            "hsn_sac",
            "comment",
            "clinical_type",
            "rate",
            "discount",
            "after_discount",
            "gst_pct",
            "gst_amount",
            "amount",
            "journey",
            "corporate_discount_name",
        ],
    )
    assert (line["comment"], line["discount"], line["after_discount"]) == (
        "Invented left cheek",
        "150.00",
        "1350.00",
    )
    _has(
        data["totals"],
        [
            "total_rate",
            "total_discount",
            "non_taxable",
            "taxable",
            "cgst",
            "sgst",
            "total_gst",
            "cess",
            "total",
        ],
    )
    assert data["payment"]["refunds"][0]["refund_number"] == refund["refund_number"]
    _has(data["footer"], [*footer, *people])

    # §10.1.4: patient, consultation, procedures, pharmacy, total to pay in figures and words, footer.
    data = _print(b, "consolidated_bill", b.scene.visit.id)
    _in_order(
        data,
        [
            "title",
            "header",
            "patient",
            "date",
            "consultation",
            "procedures",
            "pharmacy",
            "total_to_pay",
            "total_in_words",
            "footer",
        ],
    )
    _has(
        data["consultation"],
        ["visit_type", "consultation_charge", "department", "doctor", "registration_charge", "sgst", "cgst"],
    )
    _has(data["procedures"], ["lines", "total_discount"])
    assert data["total_to_pay"] == rules.money_text(D(consultation["total"]) + D(procedure["total"]))
    _has(data["footer"], ["declaration", "terms"])

    # §10.1.5: receipt (number, date, received with thanks), to, payment, added amount, bills, balance after.
    data = _print(b, "receipt", paid["id"])
    _in_order(
        data,
        [
            "title",
            "header",
            "receipt",
            "received_with_thanks",
            "patient",
            "description",
            "modes",
            "amount",
            "bills",
            "balance_after",
            "footer",
        ],
    )
    _has(data["receipt"], ["receipt_number", "date"])
    assert data["received_with_thanks"].startswith("Received with thanks the sum of Rupees")
    assert [(m["mode"], m["reference"]) for m in data["modes"]] == [("Cash", None), ("Invented Card", "4321")]
    _has(data["bills"][0], ["bill_number", "applied", "balance_after"])

    # §10.1.7 refund note: original bill, amount, reason, mode, approved by.
    data = _print(b, "refund_note", refund["id"])
    _in_order(
        data,
        [
            "title",
            "header",
            "refund",
            "patient",
            "bill",
            "amount",
            "total_in_words",
            "reason",
            "mode",
            "approved_by",
            "footer",
        ],
    )
    assert (data["bill"]["bill_number"], data["amount"], data["mode"]) == (
        procedure["bill_number"],
        "50.00",
        "Cash",
    )
    assert data["approved_by"]["name"]

    # §10.1.7 day close: opening cash, collections by mode, refunds, expenses, closing cash, difference.
    data = _print(b, "day_close", closed["id"])
    _in_order(
        data,
        [
            "title",
            "header",
            "day",
            "opening_cash",
            "collections",
            "refunds",
            "expenses_by_head",
            "expected_cash",
            "counted_cash",
            "difference",
            "difference_reason",
            "closed_by",
            "footer",
        ],
    )
    assert [(c["mode"], c["amount"]) for c in data["collections"]] == [
        ("Cash", "500.00"),
        ("Invented Card", "1000.00"),
    ]

    # Every print: the paper from the settings, the marks, one copy recorded.
    for kind, document_id in (("consultation_bill", consultation["id"]), ("receipt", paid["id"])):
        again = _print(b, kind, document_id)
        assert again["paper_size"] in ("A4", "A5") and again["marks"]["duplicate"] is True


# --- AC-BIL-05: revenue by treatment from the stored lines -------------------------------------------


def test_ac_bil_05_the_lines_journeys_split_the_revenue_by_treatment(b):
    hair = _journey(b, "Invented Hair Loss Care")
    acne = _journey(b, "Invented Acne Clearance")
    fees = [
        {"item_kind": "registration", "journey_id": hair.id},
        {"item_kind": "consultation", "journey_id": hair.id},
    ]
    consultation = ok(b.consultation(lines=fees), 201)
    procedure = ok(b.procedure(b.line(journey_id=acne.id)), 201)
    split = dict(
        b.db.execute(
            select(BillLine.journey_id, func.sum(BillLine.amount))
            .join(Bill, Bill.id == BillLine.bill_id)
            .where(
                Bill.visit_id == b.scene.visit.id, Bill.status != "cancelled", BillLine.is_active.is_(True)
            )
            .group_by(BillLine.journey_id)
        ).all()
    )
    assert split == {hair.id: D(consultation["net"]), acne.id: D(procedure["net"])}
    assert split[hair.id] == D("700.00") and split[acne.id] == D("1770.00")
    data = _print(b, "consolidated_bill", b.scene.visit.id)
    assert {line["journey"] for line in data["consultation"]["lines"]} == {"Invented Hair Loss Care"}
    assert [line["journey"] for line in data["procedures"]["lines"]] == ["Invented Acne Clearance"]


# --- T5 review F1: a migrated bill is never edited -----------------------------------------------------


def test_a_migrated_bill_is_never_edited_and_nothing_is_written(b):
    stored = {"total": D("999.00"), "net": D("1000.00"), "round_off": D("-1.00")}
    migrated = make_bill(b.scene, [Line(rate=D("847.46"))], origin="migration", stored=stored)
    before = (migrated.version, migrated.total, migrated.edit_count)
    line = b.line()
    found = error(
        b.client.put(
            f"{BILLS}/{migrated.id}",
            json={"version": migrated.version, "reason": "Invented", "lines": [line]},
            headers={**b.admin, "Idempotency-Key": "migrated-edit-1"},
        ),
        409,
        "bill_not_editable",
    )
    assert "earlier system" in found["message"]
    b.db.expire_all()
    row = b.db.get(Bill, migrated.id)
    assert (row.version, row.total, row.edit_count) == before
    assert (
        b.db.scalar(select(func.count()).select_from(BillVersion).where(BillVersion.bill_id == migrated.id))
        == 0
    )
    assert (
        b.db.scalar(
            select(func.count()).select_from(PatientLedger).where(PatientLedger.bill_id == migrated.id)
        )
        == 0
    )
    assert b.detail(migrated.id)["can"]["edit"] is False


# --- AC4: the ledger reconciles, and no float is stored ------------------------------------------------


def _floats(value: Any, where: str = "") -> list[str]:
    if isinstance(value, float):
        return [where]
    if isinstance(value, dict):
        return [f for k, v in value.items() for f in _floats(v, f"{where}.{k}")]
    if isinstance(value, list):
        return [f for i, v in enumerate(value) for f in _floats(v, f"{where}[{i}]")]
    return []


def test_the_ledger_reconciles_with_the_outstanding_and_on_account_and_no_float_is_stored(b):
    consultation = ok(b.consultation(), 201)  # 200 + 500, no fee tax: 700.00
    first = ok(b.procedure(b.line()), 201)  # 1,770.00
    second = ok(b.procedure(b.line()), 201)  # 1,770.00, edited to two: 3,540.00
    edited = ok(
        b.client.put(
            f"{BILLS}/{second['id']}",
            headers={**b.admin, "Idempotency-Key": "ledger-edit-1"},
            json={
                "version": second["version"],
                "reason": "Invented second side",
                "lines": [b.line(quantity="2")],
            },
        )
    )
    assert edited["total"] == "3540.00"
    ok(b.post(f"{BILLS}/{first['id']}/cancel", {"version": first["version"], "reason": "Invented duplicate"}))
    paid = ok(
        _pay(
            b,
            [(b.scene.cash, "1000.00"), (b.scene.card, "500.00")],
            [(consultation["id"], "700.00"), (second["id"], "300.00")],
            note="Invented note",
        ),
        201,
    )
    assert paid["on_account"] == "500.00"
    ok(
        b.post(
            f"{BILLS}/{second['id']}/refunds",
            {"amount": "200.00", "payment_mode_id": b.scene.cash.id, "reason": "Invented part refund"},
        ),
        201,
    )
    ok(
        b.post(
            f"{PAYMENTS}/{paid['id']}/allocations",
            {"version": paid["version"], "allocations": [{"bill_id": second["id"], "amount": "400.00"}]},
        )
    )
    ok(
        b.post(
            f"{API}/expenses",
            {
                "expense_head_id": b.scene.expense_head.id,
                "amount": "12.50",
                "payment_mode_id": b.scene.cash.id,
            },
        ),
        201,
    )
    closed = ok(
        b.post(
            f"{API}/day-close",
            {"date": b.scene.today().isoformat(), "opening_cash": "100.00", "counted_cash": "887.50"},
        ),
        201,
    )
    assert (closed["expected_cash"], closed["difference"]) == ("887.50", "0.00")

    history = ok(b.get(f"{API}/patients/{b.scene.patient.id}/history"))
    # second: 3,540.00 less (300 + 400 - 200) received; the cancelled bill owes nothing.
    assert (history["outstanding"], history["on_account"]) == ("3040.00", "100.00")
    listed = ok(b.get(f"{API}/outstanding", patient_id=b.scene.patient.id))
    assert sum((D(i["balance"]) for i in listed["items"]), D(0)) == D(history["outstanding"])
    assert listed["on_account"] == [{"patient_id": b.scene.patient.id, "amount": history["on_account"]}]
    entries = b.db.execute(
        select(PatientLedger.entry_kind, PatientLedger.amount)
        .where(PatientLedger.patient_id == b.scene.patient.id)
        .order_by(PatientLedger.id)
    ).all()
    assert [(kind, amount) for kind, amount in entries] == [
        ("bill", D("700.00")),
        ("bill", D("1770.00")),
        ("bill", D("1770.00")),
        ("bill_adjust", D("1770.00")),
        ("bill_cancel", D("-1770.00")),
        ("payment", D("-1500.00")),
        ("refund", D("200.00")),
    ]
    opening = D(0)  # no migrated opening balance for an invented patient
    assert opening + sum((amount for _, amount in entries), D(0)) == D(history["outstanding"]) - D(
        history["on_account"]
    )

    stored = b.db.scalars(
        select(IdempotencyRequest).where(IdempotencyRequest.user_id == b.scene.world.users["admin"].id)
    ).all()
    assert len(stored) >= 10, [row.endpoint for row in stored]
    # Every stored answer, one by one: two answers of one endpoint are both walked.
    found = [(row.id, row.endpoint, where) for row in stored for where in _floats(row.response_body)]
    assert found == []
    assert all("Invented" not in str(row.response_body) for row in stored)
