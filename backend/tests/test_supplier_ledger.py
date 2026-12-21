"""The supplier ledger reads (F-14-T3; task #89; Master PRD F-14-T03; PRD #86 req. 6; REQ-PHA-009; tech
spec #86 §Architecture supplier payments and the ledger, §Contracts supplier routes, §Testing T3).

AC3: the running balance and the supplier's balance are right after invoices, payments, returns and
cancels; they are computed on read from the append-only ledger (never stored), at the user's branches
only; invoice outstanding and status on read; the balance equals the open invoices' outstanding less
the credit on account; values to the paisa, rounding half to even. Every name, number and amount is
invented (inv#8).
"""

from datetime import timedelta
from decimal import Decimal

import pytest

from app.modules.pharmacy import rules
from tests.appointments_support import error, ok
from tests.conftest import sign_in
from tests.supplier_support import BRANCH_HEADER, SUP, SupplierScene, make_scene

D = Decimal


@pytest.fixture
def s(client, db, world) -> SupplierScene:
    return make_scene(client, db, world)


def _small(s: SupplierScene, **over):
    """A line of 5 at 10.00 with GST 12 %: 50.00 + 3.00 + 3.00 = 56.00."""
    return s.line(quantity="5", free_quantity="0", rate="10.00", batch_number="INV-B2", **over)


def test_running_balance_after_invoices_payments_returns_and_cancels(s: SupplierScene):
    one = s.saved()  # 280.00
    two = s.saved(_small(s))  # 56.00
    pay = s.paid("300.00", (one, "280.00"), (two, "20.00"))
    ret = s.returned(two, "1")  # 10.00 + 0.60 + 0.60 = 11.20 (to the paisa), applied in full (36.00 open)
    assert (ret["total"], ret["applied_amount"]) == ("11.20", "11.20")
    ok(s.cancel_payment(pay))
    three = s.saved()
    ok(s.cancel(three), 200)
    body = ok(s.supplier_ledger())
    rows = [(i["entry_type"], i["debit"], i["credit"], i["running_balance"]) for i in body["items"]]
    assert rows == [
        ("invoice", "280.00", "0.00", "280.00"),
        ("invoice", "56.00", "0.00", "336.00"),
        ("payment", "0.00", "300.00", "36.00"),
        ("return", "0.00", "11.20", "24.80"),
        ("payment_cancel", "300.00", "0.00", "324.80"),
        ("invoice", "280.00", "0.00", "604.80"),
        ("invoice_cancel", "0.00", "280.00", "324.80"),
    ]
    refs = [i["reference"] for i in body["items"]]
    assert (
        refs[0] == one["entry_number"]
        and refs[2] == pay["payment_number"]
        and refs[3] == ret["return_number"]
    )
    for item in body["items"]:
        assert all(isinstance(item[n], str) for n in ("debit", "credit", "running_balance"))
    assert (body["balance"], body["credit_on_account"], body["opening_balance"]) == ("324.80", "0.00", "0.00")
    outstanding = {i["id"]: i["outstanding"] for i in body["open_invoices"]}
    assert outstanding == {one["id"]: "280.00", two["id"]: "44.80"}
    # The balance is the open invoices' outstanding less the credit on account.
    assert D(body["balance"]) == sum(D(v) for v in outstanding.values()) - D(body["credit_on_account"])
    # Nothing is stored: the ledger rows carry no balance column, and they were never changed.
    assert all(e.version == 1 for e in s.ledger_rows())
    assert not hasattr(s.ledger_rows()[0], "balance")


def test_balance_with_credit_on_account_from_payments_and_returns(s: SupplierScene):
    invoice = s.saved()  # 280.00
    s.paid("300.00", (invoice, "270.00"))  # 30.00 on account
    s.returned(invoice, "1")  # 23.33 (one of 12 units at average cost): 10.00 applied, 13.33 on account
    body = ok(s.supplier_ledger())
    assert (body["balance"], body["credit_on_account"]) == ("-43.33", "43.33")
    assert body["open_invoices"] == []
    listed = {r["id"]: r for r in ok(s.client.get(SUP, headers=s.pharmacist))["items"]}
    assert (listed[s.sup_in.id]["balance"], listed[s.sup_in.id]["credit_on_account"]) == ("-43.33", "43.33")


def test_open_invoices_status_due_overdue_part_paid_oldest_first(s: SupplierScene):
    old = s.saved(invoice_date=(s.today - timedelta(days=40)).isoformat())  # due 10 days ago
    new = s.saved()
    s.paid("80.00", (new, "80.00"))
    body = ok(s.supplier_ledger())
    assert [(i["id"], i["status"]) for i in body["open_invoices"]] == [
        (old["id"], rules.OVERDUE), (new["id"], rules.PART_PAID),
    ]  # fmt: skip
    first = body["open_invoices"][0]
    assert (first["grand_total"], first["outstanding"], first["due_date"]) == (
        "280.00", "280.00", (s.today - timedelta(days=10)).isoformat(),
    )  # fmt: skip
    assert body["overdue"] == "280.00"
    # A supplier with no credit period is never overdue.
    s.saved(supplier_id=s.sup_out.id, invoice_date=(s.today - timedelta(days=400)).isoformat())
    far = ok(s.supplier_ledger(s.sup_out.id))
    assert far["open_invoices"][0]["status"] == rules.DUE and far["open_invoices"][0]["due_date"] is None
    assert far["overdue"] == "0.00"
    listed = {r["id"]: r for r in ok(s.client.get(SUP, headers=s.pharmacist))["items"]}
    assert listed[s.sup_in.id]["overdue"] == "280.00" and listed[s.sup_in.id]["balance"] == "480.00"
    assert listed[s.sup_out.id]["overdue"] == "0.00"


def test_date_filter_carries_the_opening_balance(s: SupplierScene):
    s.saved(invoice_date=(s.today - timedelta(days=20)).isoformat())  # 280.00
    s.paid("100.00", paid_on=(s.today - timedelta(days=15)).isoformat())
    s.saved(_small(s))  # 56.00 today
    body = ok(s.supplier_ledger(**{"from": (s.today - timedelta(days=10)).isoformat()}))
    assert body["opening_balance"] == "180.00"
    assert [(i["entry_type"], i["running_balance"]) for i in body["items"]] == [("invoice", "236.00")]
    upto = ok(s.supplier_ledger(to=(s.today - timedelta(days=16)).isoformat()))
    assert [(i["entry_type"], i["running_balance"]) for i in upto["items"]] == [("invoice", "280.00")]
    assert upto["balance"] == "236.00"  # the supplier's balance is always the whole ledger


def test_pages_keep_the_running_balance(s: SupplierScene, set_setting):
    set_setting("patients.page_size", 2, organisation_id=s.org)
    for _ in range(3):
        s.saved(_small(s))
    first = ok(s.supplier_ledger(page=1))
    second = ok(s.supplier_ledger(page=2))
    assert (first["total"], first["page_size"]) == (3, 2)
    assert [i["running_balance"] for i in first["items"]] == ["56.00", "112.00"]
    assert [i["running_balance"] for i in second["items"]] == ["168.00"]


def test_balances_count_only_the_users_branches(s: SupplierScene, other_world):
    s.saved()  # 280.00 at the first branch
    ok(
        s.save(s.body(_small(s)), headers={**s.admin, BRANCH_HEADER: str(s.a2.id)}), 201
    )  # 56.00 at the second
    assert ok(s.supplier_ledger())["balance"] == "280.00"  # the pharmacist: first branch only
    both = ok(s.supplier_ledger(headers=s.manager))
    assert both["balance"] == "336.00" and len(both["items"]) == 2
    listed = {r["id"]: r for r in ok(s.client.get(SUP, headers=s.pharmacist))["items"]}
    assert listed[s.sup_in.id]["balance"] == "280.00"
    outsider = sign_in(s.client, other_world.users["admin"].username)
    error(s.supplier_ledger(headers=outsider), 404, "not_found")
    assert all(r["id"] != s.sup_in.id for r in ok(s.client.get(SUP, headers=outsider))["items"])


def test_permissions_on_the_supplier_reads(s: SupplierScene):
    error(s.client.get(SUP, headers=s.desk), 403, "forbidden")
    error(s.supplier_ledger(headers=s.desk), 403, "forbidden")
    ok(s.client.get(SUP, headers=s.manager))
    ok(s.supplier_ledger(headers=s.manager))
