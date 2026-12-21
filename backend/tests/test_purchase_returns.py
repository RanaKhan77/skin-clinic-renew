"""Purchase returns to the supplier (F-14-T3; task #89; Master PRD F-14-T03; PRD #86 req. 5;
REQ-PHA-008; tech spec #86 §Architecture purchase return, decision 11, §Contracts return routes, lock
order, §Testing T3).

AC1 a return lowers the batch through the one stock writer and posts a ledger credit (the debit note)
with a number from the ``purchase_return`` series; more than the line (quantity + free - already
returned) or than on hand is refused; two simultaneous returns on one batch keep the stock
non-negative (two real sessions). The credit is applied to its own invoice up to the outstanding, the
rest stays on account; value = quantity x the line's average net rate (bought + free) with the line's
GST, exact to the paisa with no round-off (Product Owner decisions 7892553583 and 7900908941 on #86).
Idempotency, stale batch version, permissions and isolation. Every name, number
and batch is invented (inv#8).
"""

from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.pharmacy import returns, rules
from app.modules.pharmacy.models import MedicineBatch, PurchaseReturn, StockMovement
from app.modules.pharmacy.return_schemas import ReturnIn
from tests.appointments_support import error, ok
from tests.conftest import sign_in
from tests.journeys_support import own_session, race
from tests.supplier_support import API, BRANCH_HEADER, R, SupplierScene, committed_invoice, key, make_scene

D = Decimal
MONEY = ("rate", "taxable", "cgst", "sgst", "igst", "round_off", "total", "applied_amount", "on_account")


@pytest.fixture
def s(client, db, world) -> SupplierScene:
    return make_scene(client, db, world)


def _returns(s: SupplierScene) -> list[PurchaseReturn]:
    s.db.expire_all()
    return list(s.db.scalars(select(PurchaseReturn).order_by(PurchaseReturn.id)))


# --- AC1: stock down, credit posted ----------------------------------------------------------------


def test_a_return_lowers_the_batch_and_posts_a_credit(s: SupplierScene):
    invoice = s.saved()  # 10 + 2 free at 25.00, GST 12 % inside the state: 280.00
    batch_id = invoice["lines"][0]["medicine_batch_id"]
    ret = s.returned(invoice, "3")
    assert s.batch(batch_id).quantity == D("9")
    moves = s.movements(batch_id)
    assert [(m.kind, m.quantity, m.quantity_after) for m in moves][-1] == (
        rules.PURCHASE_RETURN,
        D("-3"),
        D("9"),
    )
    assert moves[-1].purchase_return_id == ret["id"]
    assert s.batch(batch_id).quantity == rules.quantity_from(moves)
    # At the line's average cost (Product Owner decision 7892553583): 3 of 12 units (10 + 2 free) of a
    # 250.00 line = 62.50 + 3.75 + 3.75 = 70.00 (the debit note), applied to its invoice.
    assert (ret["quantity"], ret["rate"], ret["taxable"], ret["cgst"], ret["sgst"], ret["igst"]) == (
        "3.000", "20.83", "62.50", "3.75", "3.75", "0.00",
    )  # fmt: skip
    assert (ret["total"], ret["round_off"], ret["applied_amount"], ret["on_account"]) == (
        "70.00", "0.00", "70.00", "0.00",
    )  # fmt: skip
    for name in MONEY + ("quantity",):
        assert isinstance(ret[name], str), name
    assert ret["return_number"].startswith(f"{s.a1.code}/PR/")
    assert ret["supplier_invoice_id"] == invoice["id"] and ret["supplier_id"] == s.sup_in.id
    assert ret["medicine_batch_id"] == batch_id and ret["returned_on"] == s.today.isoformat()
    entries = [e for e in s.ledger_rows() if e.entry_type == "return"]
    assert [(e.debit, e.credit, e.purchase_return_id, e.supplier_invoice_id) for e in entries] == [
        (D("0"), D("70.00"), ret["id"], invoice["id"])
    ]
    assert s.open_invoice(invoice["id"])["outstanding"] == "210.00"


def test_return_numbers_follow_the_series(s: SupplierScene):
    invoice = s.saved()
    one = s.returned(invoice, "1")
    two = s.returned(invoice, "1")
    assert int(two["return_number"].rsplit("/", 1)[1]) == int(one["return_number"].rsplit("/", 1)[1]) + 1


def test_more_than_the_line_is_refused(s: SupplierScene):
    invoice = s.saved()  # line: 10 + 2 free
    batch_id = invoice["lines"][0]["medicine_batch_id"]
    e = error(s.return_(s.return_body(invoice, "12.001")), 422, "return_exceeds_line")
    assert e["field"] == "quantity"
    s.returned(invoice, "10")
    error(s.return_(s.return_body(invoice, "3")), 422, "return_exceeds_line")
    # The rest of the line (2) may still go back.
    s.returned(invoice, "2")
    assert s.batch(batch_id).quantity == D("0")
    assert len(_returns(s)) == 2


def test_more_than_on_hand_is_refused_and_changes_nothing(s: SupplierScene):
    invoice = s.saved(s.line(quantity="10", free_quantity="0"))
    batch_id = invoice["lines"][0]["medicine_batch_id"]
    s.take_out(batch_id, "8")
    error(s.return_(s.return_body(invoice, "3")), 409, "stock_insufficient")
    assert s.batch(batch_id).quantity == D("2")
    assert _returns(s) == []
    assert [e.entry_type for e in s.ledger_rows()] == ["invoice"]
    s.returned(invoice, "2")
    assert s.batch(batch_id).quantity == D("0")


def test_the_credit_is_applied_up_to_the_outstanding_and_the_rest_is_on_account(s: SupplierScene):
    invoice = s.saved()  # 280.00
    s.paid("270.00", (invoice, "270.00"))
    ret = s.returned(invoice, "1")  # 20.83 + 1.25 + 1.25 = 23.33 (to the paisa) against 10.00 outstanding
    assert (ret["total"], ret["applied_amount"], ret["on_account"]) == ("23.33", "10.00", "13.33")
    row = s.db.get(PurchaseReturn, ret["id"])
    assert row is not None and row.applied_amount == D("10.00")
    body = ok(s.supplier_ledger())
    assert body["balance"] == "-13.33"
    assert body["credit_on_account"] == "13.33"
    assert all(i["id"] != invoice["id"] for i in body["open_invoices"])  # paid: not open


def test_value_from_the_net_rate_exact_to_the_paisa(s: SupplierScene):
    """A return is a debit note, valued exactly to the paisa with no round-off (Product Owner decision
    7900908941 on #86); the invoice keeps its rupee total, so the invoice's own round-off stays owed."""
    invoice = s.saved(s.line(quantity="3", free_quantity="0", rate="25.00", discount_pct="10"))
    assert invoice["totals"]["grand_total"] == "76.00"
    ret = s.returned(invoice, "3")
    # 3 x 22.50 = 67.50 + 4.05 + 4.05 = 75.60 exactly.
    assert (ret["rate"], ret["taxable"], ret["cgst"], ret["sgst"], ret["round_off"], ret["total"]) == (
        "22.50", "67.50", "4.05", "4.05", "0.00", "75.60",
    )  # fmt: skip
    assert ret["applied_amount"] == "75.60"
    assert s.open_invoice(invoice["id"])["outstanding"] == "0.40"


def test_returned_free_units_are_valued_at_the_lines_average_cost(s: SupplierScene):
    """Product Owner decision 7892553583 on #86: each returned unit is the line's cost over all its units,
    bought and free. 10 + 10 free at 10.00 with GST 12 % costs 112.00: 10 back credit 56.00, all 20 112.00."""
    invoice = s.saved(s.line(quantity="10", free_quantity="10", rate="10.00"))
    assert invoice["totals"]["grand_total"] == "112.00"
    first = s.returned(invoice, "10")
    assert (first["rate"], first["taxable"], first["cgst"], first["sgst"], first["total"]) == (
        "5.00", "50.00", "3.00", "3.00", "56.00",
    )  # fmt: skip
    second = s.returned(invoice, "10")
    assert second["total"] == "56.00"
    assert all(i["id"] != invoice["id"] for i in ok(s.supplier_ledger())["open_invoices"])  # fully credited
    credits = [e.credit for e in s.ledger_rows() if e.entry_type == "return"]
    assert sum(credits, D(0)) == D("112.00")
    whole = s.saved(s.line(quantity="10", free_quantity="10", rate="10.00", batch_number="INV-B9"))
    every = s.returned(whole, "20")
    assert (every["rate"], every["taxable"], every["cgst"], every["sgst"], every["total"]) == (
        "5.00", "100.00", "6.00", "6.00", "112.00",
    )  # fmt: skip


def test_a_line_with_no_free_quantity_is_valued_at_its_net_rate_as_before(s: SupplierScene):
    invoice = s.saved(s.line(quantity="10", free_quantity="0"))  # 250.00 + 15.00 + 15.00 = 280.00
    ret = s.returned(invoice, "3")
    assert (ret["rate"], ret["taxable"], ret["cgst"], ret["sgst"], ret["total"]) == (
        "25.00", "75.00", "4.50", "4.50", "84.00",
    )  # fmt: skip


def test_partial_returns_of_a_line_never_credit_more_than_its_cost(s: SupplierScene):
    """2 + 1 free at 10.00, no GST: the line costs 20.00 and a unit 6.67 to the paisa; three returns of
    one unit credit 6.67, 6.67 and the remainder 6.66, never more than the line."""
    invoice = s.saved(s.line(s.zero, quantity="2", free_quantity="1", rate="10.00"))
    assert invoice["totals"]["grand_total"] == "20.00"
    got = [s.returned(invoice, "1") for _ in range(3)]
    assert [r["taxable"] for r in got] == ["6.67", "6.67", "6.66"]
    assert [r["total"] for r in got] == ["6.67", "6.67", "6.66"]
    assert sum((D(r["total"]) for r in got), D(0)) == D("20.00")
    assert all(r["round_off"] == "0.00" for r in got)


def test_a_no_free_line_returned_one_at_a_time_credits_its_exact_cost(s: SupplierScene):
    """3 at 10.00 with GST 12 %: the line is 30.00 + 1.80 + 1.80 = 33.60 (the invoice 34.00 by the
    rupee rule). Returned one at a time: 11.20 + 11.20 + 11.20 = 33.60, no round-off. The invoice's
    outstanding keeps its own round-off (0.40) in paise, and the supplier ledger agrees with it."""
    invoice = s.saved(s.line(quantity="3", free_quantity="0", rate="10.00"))
    assert invoice["totals"]["grand_total"] == "34.00"
    got = [s.returned(invoice, "1") for _ in range(3)]
    assert [(r["total"], r["round_off"], r["applied_amount"]) for r in got] == [
        ("11.20", "0.00", "11.20")
    ] * 3
    assert s.open_invoice(invoice["id"])["outstanding"] == "0.40"
    body = ok(s.supplier_ledger())
    assert (body["balance"], body["credit_on_account"]) == ("0.40", "0.00")
    credits = [e.credit for e in s.ledger_rows() if e.entry_type == "return"]
    assert credits == [D("11.20")] * 3


def test_small_partial_returns_of_a_discounted_line_with_free_units_have_no_round_off(s: SupplierScene):
    """11 + 5 free at 16.48 less 10 % with GST 12 %: taxable 163.15, CGST 9.79, SGST 9.79, the line 182.73
    (the invoice 183.00). A unit is 16.48 x 0.9 x 11 / 16 = 10.197 -> 10.20 + 0.61 + 0.61 = 11.42; fifteen
    single returns, then the last takes what is left: 10.15 + 0.64 + 0.64 = 11.43. Every round-off is 0 and
    the returns add up to 182.73 exactly."""
    invoice = s.saved(s.line(quantity="11", free_quantity="5", rate="16.48", discount_pct="10"))
    line = invoice["lines"][0]
    assert (line["taxable"], line["cgst"], line["sgst"], line["amount"]) == (
        "163.15",
        "9.79",
        "9.79",
        "182.73",
    )
    assert invoice["totals"]["grand_total"] == "183.00"
    got = [s.returned(invoice, "1") for _ in range(16)]
    assert all(r["round_off"] == "0.00" for r in got)
    assert all(D(r["total"]) == D(r["taxable"]) + D(r["cgst"]) + D(r["sgst"]) for r in got)
    assert [r["total"] for r in got[:15]] == ["11.42"] * 15
    assert (got[-1]["taxable"], got[-1]["cgst"], got[-1]["sgst"], got[-1]["total"]) == (
        "10.15", "0.64", "0.64", "11.43",
    )  # fmt: skip
    assert sum((D(r["total"]) for r in got), D(0)) == D("182.73")
    assert s.open_invoice(invoice["id"])["outstanding"] == "0.27"


def _detail(s: SupplierScene, invoice: dict) -> dict:
    return ok(s.client.get(f"{API}/purchases/{invoice['id']}", headers=s.pharmacist))["invoice"]


def test_a_fully_returned_invoice_rounded_up_is_settled_by_paying_its_round_off(s: SupplierScene):
    """The invoice is 33.60 rounded up to 34.00; all of it goes back for 33.60. Its own round-off (0.40)
    is still owed, so it shows part paid; a payment of 0.40 settles it and the supplier's balance is 0."""
    invoice = s.saved(s.line(quantity="3", free_quantity="0", rate="10.00"))
    assert (invoice["totals"]["round_off"], invoice["totals"]["grand_total"]) == ("0.40", "34.00")
    s.returned(invoice, "3")
    got = _detail(s, invoice)
    assert (got["outstanding"], got["display_status"]) == ("0.40", "part_paid")
    error(s.pay(s.pay_body("1.00", (invoice, "0.41"))), 422, "allocation_exceeds_outstanding")
    s.paid("0.40", (invoice, "0.40"))
    got = _detail(s, invoice)
    assert (got["outstanding"], got["display_status"]) == ("0.00", "paid")
    body = ok(s.supplier_ledger())
    assert (body["balance"], body["credit_on_account"], body["open_invoices"]) == ("0.00", "0.00", [])


def test_a_fully_returned_invoice_rounded_down_is_paid_and_its_round_off_is_on_account(s: SupplierScene):
    """The invoice is 11.20 rounded down to 11.00; all of it goes back for 11.20: 11.00 settles the
    invoice and 0.20 stays on the supplier's account, as in the ledger balance."""
    invoice = s.saved(s.line(quantity="1", free_quantity="0", rate="10.00"))
    assert (invoice["totals"]["round_off"], invoice["totals"]["grand_total"]) == ("-0.20", "11.00")
    ret = s.returned(invoice, "1")
    assert (ret["total"], ret["round_off"], ret["applied_amount"], ret["on_account"]) == (
        "11.20", "0.00", "11.00", "0.20",
    )  # fmt: skip
    got = _detail(s, invoice)
    assert (got["outstanding"], got["display_status"]) == ("0.00", "paid")
    body = ok(s.supplier_ledger())
    assert (body["balance"], body["credit_on_account"], body["open_invoices"]) == ("-0.20", "0.20", [])


def test_inter_state_return_uses_igst(s: SupplierScene):
    invoice = s.saved(supplier_id=s.sup_out.id)
    ret = s.returned(invoice, "1")
    # One of 12 units (10 + 2 free): 20.83 + IGST 2.50 = 23.33, to the paisa.
    assert (ret["cgst"], ret["sgst"], ret["igst"], ret["total"]) == ("0.00", "0.00", "2.50", "23.33")


def test_a_cancelled_invoice_cannot_be_returned_and_a_returned_one_cannot_be_cancelled(s: SupplierScene):
    gone = s.saved()
    body = s.return_body(gone, "1")
    ok(s.cancel(gone), 200)
    body["batch_version"] = s.batch(gone["lines"][0]["medicine_batch_id"]).version
    error(s.return_(body), 409, "invoice_cancelled")
    kept = s.saved()
    s.returned(kept, "1")
    error(s.cancel(kept), 409, "invoice_has_returns")


def test_stale_batch_version_and_bad_values_refused(s: SupplierScene):
    invoice = s.saved()
    stale = s.return_body(invoice, "1")
    s.returned(invoice, "1")
    error(s.return_(stale), 409, "stale_record")
    e = error(s.return_(s.return_body(invoice, "1", reason="  ")), 422, "required")
    assert e["field"] == "reason"
    for bad in ("0", "-1", "1.0001"):
        e = error(s.return_(s.return_body(invoice, bad)), 422, "invalid_value")
        assert e["field"] == "quantity"
    e = error(s.return_(s.return_body(invoice, "1", batch_version=None)), 422, "version_required")
    assert len(_returns(s)) == 1


def test_one_idempotency_key_makes_one_return(s: SupplierScene):
    invoice = s.saved()
    body = s.return_body(invoice, "2")
    idem = key()
    first = ok(s.return_(body, idem=idem), 201)["return"]
    replay = s.return_(body, idem=idem)
    assert replay.status_code == 201 and replay.headers.get("Idempotent-Replay") == "true"
    assert replay.json() == {"return": first}
    assert all(isinstance(replay.json()["return"][n], str) for n in MONEY)
    assert len(_returns(s)) == 1
    assert s.batch(invoice["lines"][0]["medicine_batch_id"]).quantity == D("10")


def test_permissions_and_list(s: SupplierScene):
    invoice = s.saved()
    body = s.return_body(invoice, "1")
    error(s.return_(body, headers=s.manager), 403, "forbidden")
    error(s.return_(body, headers=s.desk), 403, "forbidden")
    ret = s.returned(invoice, "1")
    listed = ok(s.client.get(R, headers=s.manager))  # pharmacy.view
    assert [r["id"] for r in listed["items"]] == [ret["id"]] and listed["total"] == 1
    assert listed["items"][0]["entry_number"] == invoice["entry_number"]
    error(s.client.get(R, headers=s.desk), 403, "forbidden")


def test_another_branch_or_organisation_answers_not_found(s: SupplierScene, other_world):
    theirs = ok(s.save(s.body(), headers={**s.admin, BRANCH_HEADER: str(s.a2.id)}), 201)["invoice"]
    body = s.return_body(theirs, "1")
    error(s.return_(body), 404, "not_found")  # the pharmacist works at the first branch only
    mine = s.saved()
    outsider = sign_in(s.client, other_world.users["admin"].username)
    error(s.return_(s.return_body(mine, "1"), headers=outsider), 404, "not_found")
    listed = ok(s.client.get(R, headers=outsider))
    assert listed["items"] == []


# --- AC1: two simultaneous returns on one batch (two real sessions) -------------------------------


def test_two_simultaneous_returns_on_one_batch_keep_the_stock_non_negative(engine):
    with committed_invoice(engine) as c:

        def return_five(session: Session) -> int:
            version = session.scalar(select(MedicineBatch.version).where(MedicineBatch.id == c.batch_id))
            body = ReturnIn(
                invoice_line_id=c.line_id, quantity=D("5"), reason="Invented: race", batch_version=version
            )
            return int(returns.record(session, c.actor, body)["return"]["id"])

        first, second, waited, _ = race(engine, c, return_five, return_five)
        assert first == "ok"
        assert waited, "the second return did not wait for the first one's row lock"
        assert second in ("stock_insufficient", "stale_record")
        with own_session(engine) as check:
            batch = check.get(MedicineBatch, c.batch_id)
            assert batch is not None and batch.quantity == D("3")
            moves = list(
                check.scalars(
                    select(StockMovement)
                    .where(StockMovement.medicine_batch_id == c.batch_id)
                    .order_by(StockMovement.id)
                )
            )
            assert [m.quantity for m in moves] == [D("10"), D("-2"), D("-5")]
            assert rules.quantity_from(moves) == batch.quantity
            count = check.scalar(
                select(func.count())
                .select_from(PurchaseReturn)
                .where(PurchaseReturn.medicine_batch_id == c.batch_id)
            )
            assert count == 1
