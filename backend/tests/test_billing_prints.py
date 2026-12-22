"""The print data and the print record of the consultation, procedure and consolidated bills (F-11-T3; task
#98; PRD #95 req. 4, 18, 19; REQ-PRT-002 to REQ-PRT-008, AC-BIL-04; tech spec #95 §Architecture, Prints,
§Testing T3).

AC1 the print data carries the header (with a branch override), the paper size, the footer texts, who
prepared, billed and settled, the stored amounts, the round-off only when it is not zero, the amount in
words, CANCELLED, "Edited on" and the journey names; AC2 a print reads stored values only (a migrated bill
and a master change after billing); AC3 the copy counter (copy 1 the original, every later copy
DUPLICATE, two real sessions) and the audit row that holds no bill text, isolation and rights. All names,
numbers and amounts are invented (inv#8).
"""

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import Connection, delete, func, select, text
from sqlalchemy.orm import Session

from app.devdata.synthetic import Synthetic
from app.modules.audit.models import AuditLog
from app.modules.billing import printlog, rules
from app.modules.billing.models import Bill, BillLine, DocumentPrint
from app.modules.journeys.models import TreatmentJourney
from app.modules.masters.models.treatments import TreatmentCategory
from app.modules.org.models import Branch, Organisation
from app.modules.settings.models import NumberSeriesCounter
from tests.billing_factory import Line, make_bill, make_payment, make_scene
from tests.conftest import PASSWORD, sign_in

D = Decimal
PRINTS = "/api/v1/billing/prints"
WAIT_SECONDS = 5.0
JOIN_SECONDS = 15.0


@pytest.fixture
def scene(db, world):
    return make_scene(db, world)


@pytest.fixture
def admin(client, world):
    return sign_in(client, world.users["admin"].username)


def _print(client, headers, kind, document_id, purpose="print", expect=200):
    r = client.post(PRINTS, json={"kind": kind, "id": document_id, "purpose": purpose}, headers=headers)
    assert r.status_code == expect, r.text
    return r.json()


def _journey(scene, name):
    cat = TreatmentCategory(organisation_id=scene.org, name=name)
    scene.db.add(cat)
    scene.db.flush()
    journey = TreatmentJourney(
        organisation_id=scene.org,
        branch_id=scene.branch.id,
        patient_id=scene.patient.id,
        treatment_category_id=cat.id,
        doctor_id=scene.doctor_id,
        start_date=scene.today(),
        status="active",
        origin="patient",
    )
    scene.db.add(journey)
    scene.db.flush()
    return journey


def _consultation(scene, **kw):
    return make_bill(
        scene,
        [
            Line(rate=D("200.00"), item_kind="registration"),
            Line(rate=D("500.00"), item_kind="consultation"),
        ],
        kind="consultation",
        **kw,
    )


# --- AC1: the consultation bill ------------------------------------------------------------------------


def test_consultation_bill_data_has_header_footer_amounts_and_people(client, admin, scene, set_setting):
    org = scene.org
    scene.branch.display_name = "Invented Branch Clinic"
    set_setting("print.declaration_text", "Invented declaration text.", organisation_id=org)
    set_setting("print.terms_text", "Invented terms text.", organisation_id=org)
    set_setting("org.clinic_type", "Invented Skin Clinic", organisation_id=org)
    scene.patient.address = "12 Invented Lane"
    bill = _consultation(scene)
    make_payment(scene, D("300.00"), bill=bill)
    data = _print(client, admin, "consultation_bill", bill.id)

    assert (data["kind"], data["copy_number"], data["duplicate"]) == ("consultation_bill", 1, False)
    assert data["header"]["name"] == "Invented Branch Clinic"
    assert data["clinic_type"] == "Invented Skin Clinic"
    assert data["paper_size"] == "A4"
    footer = data["footer"]
    assert (footer["declaration"], footer["terms"]) == ("Invented declaration text.", "Invented terms text.")
    assert footer["computer_generated"] == "This is a computer-generated document."
    assert footer["prepared_by"]["name"] == scene.world.users["admin"].full_name
    assert footer["billed_by"]["name"] == scene.world.users["admin"].full_name
    assert footer["settled_by"] is None
    assert data["patient"]["full_name"] == "Invented Patient Zero"
    assert data["patient"]["patient_number"] == "INVP00000"
    assert data["patient"]["address"] == "12 Invented Lane"
    assert data["visit"]["visit_number"] == scene.visit.visit_number
    assert data["bill"]["bill_number"] == bill.bill_number
    # Stored amounts as decimal strings: 700.00 + 18% = 826.00, no round-off.
    assert [line["item_kind"] for line in data["lines"]] == ["registration", "consultation"]
    assert [line["amount"] for line in data["lines"]] == ["236.00", "590.00"]
    assert data["totals"]["total"] == "826.00"
    assert data["totals"]["round_off"] is None
    assert data["totals"]["total_gst"] == "126.00"
    assert data["total_in_words"] == "Rupees Eight Hundred Twenty Six Only"
    assert data["payment"]["received"] == "300.00"
    assert data["payment"]["balance_due"] == "526.00"
    assert data["payment"]["status"] == "part_paid"
    assert [m["mode"] for m in data["payment"]["payments"][0]["modes"]] == ["Cash"]
    assert data["marks"] == {"duplicate": False, "cancelled": None, "edited_on": None}


def test_round_off_is_printed_only_when_it_is_not_zero(client, admin, scene):
    bill = make_bill(
        scene, [Line(rate=D("1000.00"), tax=rules.Tax()), Line(rate=D("250.25"), tax=rules.Tax())]
    )
    data = _print(client, admin, "procedure_bill", bill.id)
    assert data["totals"]["net"] == "1250.25"
    assert data["totals"]["round_off"] == "-0.25"
    assert data["totals"]["total"] == "1250.00"
    assert data["total_in_words"] == "Rupees One Thousand Two Hundred Fifty Only"


def test_the_paper_size_comes_from_the_print_setting_per_print(client, admin, scene, set_setting):
    set_setting("print.paper.procedure_bill", "A5", organisation_id=scene.org)
    procedure = make_bill(scene)
    consultation = _consultation(scene)
    assert _print(client, admin, "procedure_bill", procedure.id)["paper_size"] == "A5"
    assert _print(client, admin, "consultation_bill", consultation.id)["paper_size"] == "A4"


def test_a_branch_header_override_is_used_and_the_organisation_header_otherwise(client, admin, scene):
    bill = make_bill(scene)
    other = make_bill(scene, visit=scene.new_visit(scene.new_patient("Invented Other Patient")))
    scene.branch.display_name = "Invented Override"
    assert _print(client, admin, "procedure_bill", bill.id)["header"]["name"] == "Invented Override"
    scene.branch.display_name = None
    scene.world.organisation.display_name = "Invented Organisation Name"
    assert _print(client, admin, "procedure_bill", other.id)["header"]["name"] == "Invented Organisation Name"


# --- AC1: the procedure bill ---------------------------------------------------------------------------


def test_procedure_bill_data_has_journey_names_discount_and_totals(client, admin, scene):
    acne = _journey(scene, "Invented Acne")
    bill = make_bill(
        scene,
        [
            Line(rate=D("1000.00"), journey_id=acne.id, discount_pct=D("10"), comment="Invented comment"),
            Line(rate=D("500.00"), tax=rules.Tax()),
        ],
    )
    first = scene.db.scalars(
        select(BillLine).where(BillLine.bill_id == bill.id).order_by(BillLine.line_no)
    ).first()
    assert first is not None
    first.corporate_discount_name = "Invented Corporate Plan"
    scene.db.flush()
    data = _print(client, admin, "procedure_bill", bill.id)
    one, two = data["lines"]
    assert (one["no"], two["no"]) == (1, 2)
    assert one["journey"] == "Invented Acne"
    assert two["journey"] is None
    assert one["comment"] == "Invented comment"
    assert one["corporate_discount_name"] == "Invented Corporate Plan"
    assert (one["rate"], one["gross"], one["discount"], one["after_discount"]) == (
        "1000.00",
        "1000.00",
        "100.00",
        "900.00",
    )
    assert (one["gst_pct"], one["gst_amount"], one["amount"]) == ("18.000", "162.00", "1062.00")
    assert one["hsn_sac"] == "999722"
    assert one["clinical_type"] == "cosmetic"
    totals = data["totals"]
    assert (totals["total_rate"], totals["total_discount"]) == ("1500.00", "100.00")
    assert totals["non_taxable"] == "500.00"  # the 0% line
    assert totals["taxable"] == "1400.00"
    assert (totals["cgst"], totals["sgst"], totals["total_gst"]) == ("81.00", "81.00", "162.00")
    assert totals["cess"] is None
    assert data["header"]["gstin"] == scene.branch.gstin


def test_edit_date_and_the_last_saver_are_printed_for_an_edited_bill(client, admin, scene):
    bill = make_bill(scene)
    bill.edit_count = 2
    bill.edited_by = scene.world.users["desk_" + scene.branch.code].id
    bill.edited_at = datetime.now(UTC) - timedelta(days=0)
    scene.db.flush()
    data = _print(client, admin, "procedure_bill", bill.id)
    assert data["marks"]["edited_on"] == scene.today().isoformat()
    assert data["footer"]["billed_by"]["name"] == scene.world.users["desk_" + scene.branch.code].full_name
    assert data["footer"]["prepared_by"]["name"] == scene.world.users["admin"].full_name


def test_a_paid_bill_names_who_settled_it(client, admin, scene):
    bill = make_bill(scene)
    make_payment(scene, bill.total, bill=bill)
    data = _print(client, admin, "procedure_bill", bill.id)
    assert data["payment"]["status"] == "paid"
    assert data["payment"]["balance_due"] == "0.00"
    assert data["footer"]["settled_by"]["name"] == scene.world.users["admin"].full_name
    assert data["footer"]["settled_by"]["date"] == scene.today().isoformat()


def test_a_cancelled_bill_prints_cancelled_with_reason_and_date_on_its_first_copy(client, admin, scene):
    bill = make_bill(scene)
    bill.status = rules.CANCELLED
    bill.cancel_reason = "Invented wrong patient"
    bill.cancelled_by = scene.actor.user_id
    bill.cancelled_at = datetime.now(UTC)
    scene.db.flush()
    first = _print(client, admin, "procedure_bill", bill.id)
    assert first["marks"]["cancelled"] == {
        "reason": "Invented wrong patient",
        "date": scene.today().isoformat(),
    }
    assert first["marks"]["duplicate"] is False
    assert first["payment"]["balance_due"] == "0.00"
    second = _print(client, admin, "procedure_bill", bill.id)
    assert second["marks"]["duplicate"] is True and second["marks"]["cancelled"] is not None


# --- AC1: the consolidated bill ------------------------------------------------------------------------


def test_the_consolidated_bill_has_both_treatments_and_leaves_out_a_cancelled_bill(client, admin, scene):
    hair, acne = _journey(scene, "Invented Hair Loss"), _journey(scene, "Invented Acne")
    consultation = make_bill(
        scene,
        [
            Line(rate=D("200.00"), item_kind="registration", journey_id=hair.id),
            Line(rate=D("500.00"), item_kind="consultation", journey_id=hair.id),
        ],
        kind="consultation",
    )
    procedure = make_bill(scene, [Line(rate=D("1500.00"), journey_id=acne.id, discount_pct=D("10"))])
    gone = make_bill(scene, [Line(rate=D("9999.00"))])
    gone.status = rules.CANCELLED
    gone.cancel_reason, gone.cancelled_by, gone.cancelled_at = (
        "Invented",
        scene.actor.user_id,
        datetime.now(UTC),
    )
    scene.db.flush()
    numbers_before = scene.db.scalar(select(func.sum(NumberSeriesCounter.last_number)))

    data = _print(client, admin, "consolidated_bill", scene.visit.id)

    assert data["kind"] == "consolidated_bill" and data["paper_size"] == "A4"
    assert data["patient"]["full_name"] == "Invented Patient Zero"
    assert data["consultation"]["doctor"] == "Dr Invented Billing"
    assert [line["item_kind"] for line in data["consultation"]["lines"]] == ["registration", "consultation"]
    assert [line["journey"] for line in data["procedures"]["lines"]] == ["Invented Acne"]
    assert data["procedures"]["total_discount"] == "150.00"
    block = data["consultation"]
    assert (block["registration_charge"], block["consultation_charge"]) == ("200.00", "500.00")
    assert (block["cgst"], block["sgst"]) == ("63.00", "63.00")
    assert data["pharmacy"] == {"lines": []}
    assert [b["bill_number"] for b in data["bills"]] == [consultation.bill_number, procedure.bill_number]
    assert gone.bill_number not in str(data)
    expected = consultation.total + procedure.total
    assert data["total_to_pay"] == f"{expected:.2f}"
    assert data["total_in_words"] == rules.amount_in_words(expected)
    assert data["footer"]["declaration"] is None or isinstance(data["footer"]["declaration"], str)
    # No number is taken and no bill is written: only the print record.
    assert scene.db.scalar(select(func.sum(NumberSeriesCounter.last_number))) == numbers_before
    assert scene.db.scalar(select(func.count()).select_from(Bill).where(Bill.visit_id == scene.visit.id)) == 3
    prints = scene.db.scalars(select(DocumentPrint)).all()
    assert [(p.document_kind, p.document_id, p.copy_number) for p in prints] == [
        ("consolidated_bill", scene.visit.id, 1)
    ]


def test_a_visit_with_no_bill_has_nothing_to_print_and_no_copy_is_recorded(client, admin, scene):
    body = _print(client, admin, "consolidated_bill", scene.visit.id, expect=409)
    assert body["error"]["code"] == "no_bills_to_print"
    assert scene.db.scalar(select(func.count()).select_from(DocumentPrint)) == 0


# --- AC2: stored values only ---------------------------------------------------------------------------


def test_a_migrated_bill_prints_its_stored_amounts_not_what_the_rules_would_give(client, admin, scene):
    bill = make_bill(
        scene,
        [Line(rate=D("1000.00"))],
        origin=rules.MIGRATION,
        stored={"cess": D("12.50"), "net": D("1195.50"), "round_off": D("0.00"), "total": D("1195.50")},
    )
    data = _print(client, admin, "procedure_bill", bill.id)
    assert data["totals"]["cess"] == "12.50"
    assert data["totals"]["total"] == "1195.50"
    assert data["totals"]["round_off"] is None
    assert data["total_in_words"] == "Rupees One Thousand One Hundred Ninety Five and Fifty Paise Only"
    assert data["bill"]["origin"] == "migration"


def test_a_later_rate_or_master_change_never_alters_a_reprint(client, admin, scene):
    bill = make_bill(scene, [Line(rate=D("1000.00"), name="Invented Peel")])
    first = _print(client, admin, "procedure_bill", bill.id)
    scene.tax.cgst_pct, scene.tax.sgst_pct = D("20"), D("20")
    scene.procedure.name, scene.procedure.hsn_sac = "Invented Renamed", "111111"
    scene.db.flush()
    second = _print(client, admin, "procedure_bill", bill.id)
    for key in ("lines", "totals", "total_in_words"):
        assert second[key] == first[key], key
    assert second["copy_number"] == 2


# --- AC3: the copy counter -----------------------------------------------------------------------------


def test_copy_one_is_the_original_and_every_later_copy_is_a_duplicate(client, admin, scene):
    bill = make_bill(scene)
    first = _print(client, admin, "procedure_bill", bill.id)
    second = _print(client, admin, "procedure_bill", bill.id)
    third = _print(client, admin, "procedure_bill", bill.id, purpose="download")
    assert [(d["copy_number"], d["marks"]["duplicate"]) for d in (first, second, third)] == [
        (1, False),
        (2, True),
        (3, True),
    ]
    assert [d["duplicate"] for d in (first, second, third)] == [False, True, True]


def test_a_download_after_a_print_is_a_duplicate_and_the_first_download_is_the_original(client, admin, scene):
    bill, other = make_bill(scene), _consultation(scene)
    assert _print(client, admin, "consultation_bill", other.id, purpose="download")["duplicate"] is False
    _print(client, admin, "procedure_bill", bill.id, purpose="print")
    assert _print(client, admin, "procedure_bill", bill.id, purpose="download")["duplicate"] is True


def test_each_copy_writes_one_print_row_and_one_audit_row_with_no_bill_text(client, admin, scene):
    bill = make_bill(scene)
    _print(client, admin, "procedure_bill", bill.id)
    _print(client, admin, "procedure_bill", bill.id, purpose="download")
    rows = scene.db.scalars(select(DocumentPrint).order_by(DocumentPrint.copy_number)).all()
    assert [(r.document_kind, r.document_id, r.copy_number, r.purpose) for r in rows] == [
        ("procedure_bill", bill.id, 1, "print"),
        ("procedure_bill", bill.id, 2, "download"),
    ]
    assert all(r.branch_id == bill.branch_id and r.created_by == scene.actor.user_id for r in rows)
    audits = scene.db.scalars(
        select(AuditLog).where(AuditLog.table_name == "document_print").order_by(AuditLog.id)
    ).all()
    assert [a.action for a in audits] == ["insert", "insert"]
    assert {a.record_id for a in audits} == {str(r.id) for r in rows}
    assert all(a.user_id == scene.actor.user_id for a in audits)
    text_of_audit = " ".join(str(a.after) for a in audits)
    for secret in (bill.bill_number, "Invented Patient Zero", "Invented Acne Peel", scene.patient.mobile):
        assert secret not in text_of_audit


def test_the_copy_counter_is_per_document_and_per_kind(db, scene):
    first, second = make_bill(scene), _consultation(scene)
    actor, branch = scene.actor, scene.branch.id
    taken = [
        printlog.record_print(db, actor, "procedure_bill", first.id, branch, "print"),
        printlog.record_print(db, actor, "consultation_bill", second.id, branch, "print"),
        printlog.record_print(db, actor, "procedure_bill", first.id, branch, "download"),
        printlog.record_print(db, actor, "consolidated_bill", first.id, branch, "print"),
        printlog.record_print(db, actor, "procedure_bill", first.id, branch, "print"),
    ]
    assert taken == [1, 1, 2, 1, 3]


def test_a_get_never_records_a_copy_and_the_answer_is_not_cached(client, admin, scene):
    bill = make_bill(scene)
    assert client.get(PRINTS, headers=admin).status_code == 405
    r = client.post(PRINTS, json={"kind": "procedure_bill", "id": bill.id, "purpose": "print"}, headers=admin)
    assert r.headers["cache-control"] == "no-store"
    assert scene.db.scalar(select(func.count()).select_from(DocumentPrint)) == 1


# --- AC3: isolation, rights and the shape of the request ---------------------------------------------


def test_another_organisations_document_answers_not_found_and_leaves_no_copy(client, scene, other_world):
    bill = make_bill(scene)
    stranger = sign_in(client, other_world.users["admin"].username)
    _print(client, stranger, "procedure_bill", bill.id, expect=404)
    _print(client, stranger, "consolidated_bill", scene.visit.id, expect=404)
    assert scene.db.scalar(select(func.count()).select_from(DocumentPrint)) == 0


def test_a_document_of_a_branch_the_user_does_not_hold_answers_not_found(client, db, scene):
    bill = make_bill(scene)
    gen = Synthetic(db, seed=98)
    role = gen.role(scene.world.organisation, "invented_printer", ["billing.print"])
    gen.user(
        scene.world.organisation, "invented.printer", PASSWORD, roles=[role], branches=[scene.other_branch]
    )
    headers = sign_in(client, "invented.printer")
    _print(client, headers, "procedure_bill", bill.id, expect=404)
    _print(client, headers, "consolidated_bill", scene.visit.id, expect=404)
    holder = gen.user(
        scene.world.organisation, "invented.holder", PASSWORD, roles=[role], branches=[scene.branch]
    )
    assert holder.id
    assert _print(client, sign_in(client, "invented.holder"), "procedure_bill", bill.id)["copy_number"] == 1


def test_a_bill_printed_as_the_wrong_kind_answers_not_found(client, admin, scene):
    procedure, consultation = make_bill(scene), _consultation(scene)
    _print(client, admin, "consultation_bill", procedure.id, expect=404)
    _print(client, admin, "procedure_bill", consultation.id, expect=404)
    _print(client, admin, "procedure_bill", 999_999_999, expect=404)
    assert scene.db.scalar(select(func.count()).select_from(DocumentPrint)) == 0


def test_the_print_right_is_needed_and_the_request_is_strict(client, db, scene, admin):
    bill = make_bill(scene)
    gen = Synthetic(db, seed=99)
    role = gen.role(scene.world.organisation, "invented_viewer", ["billing.view"])
    gen.user(scene.world.organisation, "invented.viewer", PASSWORD, roles=[role], branches=[scene.branch])
    viewer = sign_in(client, "invented.viewer")
    _print(client, viewer, "procedure_bill", bill.id, expect=403)
    assert (
        client.post(PRINTS, json={"kind": "procedure_bill", "id": bill.id, "purpose": "print"}).status_code
        == 401
    )
    for body in (
        {"kind": "nonsense", "id": bill.id, "purpose": "print"},
        {"kind": "procedure_bill", "id": bill.id, "purpose": "email"},
        {"kind": "procedure_bill", "id": 0, "purpose": "print"},
        {"kind": "procedure_bill", "id": bill.id, "purpose": "print", "copy": 5},
        {"kind": "procedure_bill", "purpose": "print"},
    ):
        assert client.post(PRINTS, json=body, headers=admin).status_code == 422, body
    assert scene.db.scalar(select(func.count()).select_from(DocumentPrint)) == 0


def test_a_print_that_is_not_built_yet_is_refused_without_a_copy(client, admin, scene):
    bill = make_bill(scene)
    # Every F-11 kind is built (the day close came with F-11-T6); the package receipt is F-12's.
    r = client.post(
        PRINTS, json={"kind": "package_receipt", "id": bill.id, "purpose": "print"}, headers=admin
    )
    assert r.status_code == 422
    assert scene.db.scalar(select(func.count()).select_from(DocumentPrint)) == 0


# --- AC3: two simultaneous first copies (two real sessions) -------------------------------------------


@contextmanager
def _own_session(engine) -> Iterator[Session]:
    conn: Connection = engine.connect()
    conn.execute(text("SET lock_timeout = '10s'"))
    conn.commit()
    session = Session(bind=conn, expire_on_commit=False)
    session.info["audit_disabled"] = True
    try:
        yield session
    finally:
        session.rollback()
        session.close()
        conn.rollback()
        conn.execute(text("RESET lock_timeout"))
        conn.commit()
        conn.close()


@contextmanager
def _committed_branch(engine) -> Iterator[tuple[int, int]]:
    with _own_session(engine) as setup:
        org_id: int | None = None
        try:
            gen = Synthetic(setup, seed=98)
            org = gen.organisation("PRNX")
            org_id = org.id
            branch = gen.branch(org, "PRNX1")
            setup.commit()
            yield org_id, branch.id
        finally:
            setup.rollback()
            if org_id is not None:
                setup.execute(delete(DocumentPrint).where(DocumentPrint.organisation_id == org_id))
                setup.execute(delete(Branch).where(Branch.organisation_id == org_id))
                setup.execute(delete(Organisation).where(Organisation.id == org_id))
            setup.commit()


def test_two_simultaneous_first_copies_get_copies_one_and_two(engine):
    from app.core.request_context import Actor

    with (
        _committed_branch(engine) as (org_id, branch_id),
        _own_session(engine) as first,
        _own_session(engine) as second,
    ):
        actor = Actor(user_id=None, organisation_id=org_id, all_branches=True)
        got: dict[str, int | str] = {}
        pid: list[int] = []
        ready = threading.Event()

        def run_second() -> None:
            try:
                pid.append(int(second.scalar(text("SELECT pg_backend_pid()")) or 0))
                ready.set()
                got["second"] = printlog.record_print(
                    second, actor, "procedure_bill", 4242, branch_id, "print"
                )
                second.commit()
            except Exception as exc:  # reported by the assertion below
                second.rollback()
                got["error"] = repr(exc)

        got["first"] = printlog.record_print(first, actor, "procedure_bill", 4242, branch_id, "print")
        worker = threading.Thread(target=run_second, daemon=True)
        worker.start()
        assert ready.wait(WAIT_SECONDS)
        waited = False
        deadline = time.monotonic() + WAIT_SECONDS
        with engine.connect() as watcher:
            while time.monotonic() < deadline and not waited:
                kind = watcher.execute(
                    text("SELECT wait_event_type FROM pg_stat_activity WHERE pid = :p"), {"p": pid[0]}
                ).scalar()
                watcher.rollback()
                waited = kind == "Lock"
                time.sleep(0.05)
        assert waited, f"the second copy did not wait for the first: {got}"
        first.commit()
        worker.join(JOIN_SECONDS)
        assert not worker.is_alive()
        assert got == {"first": 1, "second": 2}, got
        rows = first.scalars(select(DocumentPrint.copy_number).order_by(DocumentPrint.copy_number)).all()
        assert list(rows) == [1, 2]


# --- Review F3 and F6: the logo link and the consolidated round-off --------------------------------------


def _logo(scene, *, active=True):
    from app.modules.files.models import StoredFile

    row = StoredFile(
        organisation_id=scene.org,
        category="logo",
        storage_key=f"invented/logo-{scene.next_mobile()}",
        content_type="image/png",
        size_bytes=10,
        sha256="0" * 64,
        is_active=active,
    )
    scene.db.add(row)
    scene.db.flush()
    scene.branch.logo_file_id = row.id
    scene.db.flush()
    return row


def test_the_header_carries_a_signed_expiring_logo_link_issued_by_the_server(client, admin, scene):
    _logo(scene)
    bill = make_bill(scene)
    header = _print(client, admin, "procedure_bill", bill.id)["header"]
    assert header["logo_url"].startswith("/api/v1/files/content/")
    assert header["logo_expires_in"] > 0
    visit = _print(client, admin, "consolidated_bill", scene.visit.id)["header"]
    assert visit["logo_url"].startswith("/api/v1/files/content/")


def test_no_logo_or_a_deactivated_logo_gives_no_link_and_the_copy_is_still_recorded(client, admin, scene):
    bill = make_bill(scene)
    assert _print(client, admin, "procedure_bill", bill.id)["header"]["logo_url"] is None
    _logo(scene, active=False)
    data = _print(client, admin, "procedure_bill", bill.id)
    assert data["header"]["logo_url"] is None and data["copy_number"] == 2


def test_a_failed_logo_link_leaves_no_half_recorded_copy(client, admin, scene, monkeypatch):
    from app.modules.billing import prints

    _logo(scene)
    bill = make_bill(scene)

    def boom(*args, **kwargs):
        raise RuntimeError("link failed")

    monkeypatch.setattr(prints.files_service, "issue_link", boom)
    with pytest.raises(RuntimeError):
        client.post(PRINTS, json={"kind": "procedure_bill", "id": bill.id, "purpose": "print"}, headers=admin)
    assert scene.db.scalar(select(func.count()).select_from(DocumentPrint)) == 0


def test_the_consolidated_bill_carries_the_sum_of_the_stored_round_offs(client, admin, scene):
    make_bill(scene, [Line(rate=D("1250.25"), tax=rules.Tax())])
    data = _print(client, admin, "consolidated_bill", scene.visit.id)
    assert data["total_to_pay"] == "1250.00"
    assert data["round_off"] == "-0.25"
    other = scene.new_visit(scene.new_patient("Invented Round Patient"))
    make_bill(scene, [Line(rate=D("1000.00"), tax=rules.Tax())], visit=other)
    assert _print(client, admin, "consolidated_bill", other.id)["round_off"] is None


def test_a_payment_that_went_wholly_to_the_bill_is_flagged_so_the_page_prints_each_mode(client, admin, scene):
    whole, part = _consultation(scene), make_bill(scene)
    make_payment(scene, D("300.00"), bill=whole)
    make_payment(scene, D("2000.00"), bill=part, allocate=D("500.00"))
    one = _print(client, admin, "consultation_bill", whole.id)["payment"]["payments"][0]
    two = _print(client, admin, "procedure_bill", part.id)["payment"]["payments"][0]
    assert (one["whole"], one["applied"], one["payment_amount"]) == (True, "300.00", "300.00")
    assert (two["whole"], two["applied"], two["payment_amount"]) == (False, "500.00", "2000.00")
