"""Excel import of every master (F-04-T4; REQ-MST-007, D-26; PRD #25 req. 9; tech spec #25
§Architecture req. 9, §Reuse (openpyxl with defusedxml), §Security implications (file upload),
§Testing T4).

AC1 the template's headers equal each master's importable fields; text that could run as a formula
is escaped. AC2 (AC-MST-01) a preview reports a bad GST rate on one row and saves nothing; save stores
the valid rows and skips the bad one; a second identical import adds nothing. AC3 matching by code,
and by name where the master has no code; a locked value cannot be renamed; an inactive reference is
refused for a new row. AC4 a formula cell, an ``.xlsm``, an oversized file, a non-zip file, a zip
bomb and an entity-expansion workbook are refused without a server error. AC5 the setting off answers
409; a user without the master's manage permission is refused; the import is audited. Treatment rate
columns add a dated rate; doctor timings import.

Every workbook is built in the test with openpyxl; every name, code and number is invented.
"""

import io
import os
import struct
import time
import uuid
import zipfile
from datetime import timedelta
from decimal import Decimal

import pytest
from openpyxl import Workbook, load_workbook
from sqlalchemy import func, select

from app.devdata.synthetic import Synthetic
from app.modules.audit.models import AuditLog
from app.modules.masters.catalogue import MASTERS
from app.modules.masters.models.doctors import DoctorSchedule
from app.modules.masters.models.treatments import ProcedureRate
from tests.conftest import PASSWORD, sign_in

API = "/api/v1/admin/masters"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
TIMINGS_HEADERS = [
    "Doctor",
    "Branch",
    "Weekday",
    "Start",
    "End",
    "Slot (minutes)",
    "Break start",
    "Break end",
    "Valid from",
    "Valid to",
]


def _key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


def _made(client, headers, master, body) -> dict:
    r = client.post(f"{API}/{master}", headers={**headers, **_key()}, json=body)
    assert r.status_code == 201, (master, r.text)
    return r.json()


def _xlsx(headers: list[str], rows: list[list], *, title: str = "Data") -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = title
    ws.append(headers)
    for row in rows:
        ws.append(row)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _files(data: bytes, name: str = "invented-import.xlsx") -> dict:
    return {"file": (name, data, XLSX)}


def _preview(client, headers, master, data, name="invented-import.xlsx"):
    return client.post(f"{API}/{master}/import/preview", headers=headers, files=_files(data, name))


def _save(client, headers, master, data, name="invented-import.xlsx", key=None):
    return client.post(
        f"{API}/{master}/import/save",
        headers={**headers, "Idempotency-Key": key or uuid.uuid4().hex},
        files=_files(data, name),
    )


def _report(r) -> dict:
    assert r.status_code == 200, r.text
    return r.json()


def _errors(row: dict) -> dict[str, str]:
    return {e["field"]: e["code"] for e in row["errors"]}


def _rows(client, headers, master) -> list[dict]:
    r = client.get(f"{API}/{master}?status=all&limit=200", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["items"]


def _labels(master: str) -> list[str]:
    return [f.label for f in MASTERS[master].fields if f.importable]


def _zip_rewrite(data: bytes, replace: dict[str, bytes], add: dict[str, bytes] | None = None) -> bytes:
    """A copy of the workbook zip with some parts replaced or added."""
    source = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for item in source.infolist():
            target.writestr(item.filename, replace.get(item.filename, source.read(item.filename)))
        for name, content in (add or {}).items():
            target.writestr(name, content)
    return out.getvalue()


@pytest.fixture
def admin(client, world):
    return sign_in(client, world.users["admin"].username)


def _role_user(db, world, role_code, username, seed):
    return Synthetic(db, seed=seed).user(
        world.organisation, username, PASSWORD, roles=[world.roles[role_code]], branches=world.branches
    )


def _today(db, world):
    from app.modules.masters.billing import local_today

    return local_today(db, world.organisation.id)


# --- The setting --------------------------------------------------------------------------------


def test_setting_masters_excel_import_is_in_the_registry_default_on():
    from app.modules.settings.catalogue import CATALOGUE

    entry = CATALOGUE["masters.excel_import"]
    assert entry.type == "bool" and entry.default is True
    assert entry.scope == "organisation" and entry.stage == "built"
    assert entry.permission == "admin.settings.reports" and entry.area == "reports"


def test_catalogue_tells_the_screen_whether_import_is_on(client, admin, world, set_setting):
    entries = client.get(API, headers=admin).json()
    assert all(e["import_enabled"] is True for e in entries)
    set_setting("masters.excel_import", False, organisation_id=world.organisation.id)
    entries = client.get(API, headers=admin).json()
    assert all(e["import_enabled"] is False for e in entries)


# --- AC1: the template --------------------------------------------------------------------------


@pytest.mark.parametrize("master", sorted(MASTERS))
def test_ac1_template_headers_equal_the_importable_fields(master, client, admin):
    r = client.get(f"{API}/{master}/import/template", headers=admin)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith(XLSX)
    assert "attachment" in r.headers["content-disposition"]
    wb = load_workbook(io.BytesIO(r.content), read_only=True)
    assert wb.sheetnames[0] == "Data"
    assert "Allowed values" in wb.sheetnames
    headers = [c for c in next(wb["Data"].iter_rows(max_row=1, values_only=True)) if c is not None]
    expected = _labels(master) + (["Rate", "Rate from"] if master == "treatments" else [])
    assert headers == expected
    assert len(set(headers)) == len(headers), "two columns with the same header"


def test_ac1_doctor_photo_and_signature_are_not_importable(client, admin):
    r = client.get(f"{API}/doctors/import/template", headers=admin)
    headers = list(next(load_workbook(io.BytesIO(r.content))["Data"].iter_rows(max_row=1, values_only=True)))
    assert "Photo" not in headers and "Signature" not in headers


def test_ac1_doctor_timings_template(client, admin, world):
    r = client.get(f"{API}/doctor-timings/import/template", headers=admin)
    assert r.status_code == 200, r.text
    wb = load_workbook(io.BytesIO(r.content))
    assert [c for c in next(wb["Data"].iter_rows(max_row=1, values_only=True)) if c] == TIMINGS_HEADERS
    allowed = [c for row in wb["Allowed values"].iter_rows(values_only=True) for c in row if c is not None]
    assert world.branches[0].code in allowed


def test_ac1_template_lists_allowed_values_and_escapes_formula_text(client, admin):
    _made(client, admin, "item-categories", {"name": '=HYPERLINK("x")'})
    _made(client, admin, "item-categories", {"name": "Invented Creams"})
    old = _made(client, admin, "item-brands", {"name": "Invented Old Brand"})
    client.post(f"{API}/item-brands/{old['id']}/deactivate", headers=admin, json={"version": old["version"]})
    r = client.get(f"{API}/medicines/import/template", headers=admin)
    wb = load_workbook(io.BytesIO(r.content))
    sheet = wb["Allowed values"]
    cells = [c for row in sheet.iter_rows() for c in row if c.value is not None]
    assert all(c.data_type != "f" for c in cells), "a written cell would run as a formula"
    values = [c.value for c in cells]
    assert '\'=HYPERLINK("x")' in values
    assert "Invented Creams" in values
    assert "Invented Old Brand" not in values  # an inactive value is not offered
    for choice in ("medicine", "consumable", "retail", "H1"):
        assert choice in values


# --- AC2 (AC-MST-01): preview, save, repeat -----------------------------------------------------


def _gst_and_medicine_file() -> bytes:
    return _xlsx(
        ["Item code", "Name", "Kind", "GST rate", "Last purchase rate"],
        [
            ["IMP-001", "Invented Cream One", "medicine", "Invented GST 18", 120.5],
            ["IMP-002", "Invented Cream Two", "retail", "Invented GST 99", 80],
            ["IMP-003", "Invented Wipes", "consumable", "Invented GST 18", "15.25"],
        ],
    )


def test_ac2_preview_reports_a_bad_gst_rate_and_saves_nothing(client, admin, db, world):
    _made(client, admin, "gst-rates", {"name": "Invented GST 18", "percent": "18"})
    before = db.scalar(select(func.count()).select_from(AuditLog))
    report = _report(_preview(client, admin, "medicines", _gst_and_medicine_file()))
    rows = report["rows"]
    assert [r["row"] for r in rows] == [2, 3, 4]
    assert [r["action"] for r in rows] == ["add", "add", "add"]
    assert rows[0]["errors"] == [] and rows[2]["errors"] == []
    assert _errors(rows[1]) == {"gst_rate_id": "unknown_reference"}
    assert report["counts"] == {"rows": 3, "add": 2, "update": 0, "unchanged": 0, "errors": 1}
    # Nothing saved, nothing audited, no item code taken.
    assert _rows(client, admin, "medicines") == []
    assert db.scalar(select(func.count()).select_from(AuditLog)) == before


def test_ac2_save_stores_the_valid_rows_and_a_repeat_adds_nothing(client, admin, db, world):
    _made(client, admin, "gst-rates", {"name": "Invented GST 18", "percent": "18"})
    report = _report(_save(client, admin, "medicines", _gst_and_medicine_file()))
    assert report["saved"] == 2 and report["skipped"] == 1
    assert _errors(report["rows"][1]) == {"gst_rate_id": "unknown_reference"}
    saved = {r["values"]["item_code"]: r["values"] for r in _rows(client, admin, "medicines")}
    assert set(saved) == {"IMP-001", "IMP-003"}
    assert saved["IMP-001"]["last_purchase_rate"] == "120.50"
    assert saved["IMP-003"]["last_purchase_rate"] == "15.25"
    assert saved["IMP-003"]["kind"] == "consumable"

    again = _report(_save(client, admin, "medicines", _gst_and_medicine_file()))
    assert again["counts"]["add"] == 0 and again["saved"] == 0
    assert [r["action"] for r in again["rows"]] == ["unchanged", "add", "unchanged"]
    assert len(_rows(client, admin, "medicines")) == 2

    changed = _xlsx(
        ["Item code", "Name", "Last purchase rate"], [["IMP-001", "Invented Cream One Plus", 130]]
    )
    report = _report(_save(client, admin, "medicines", changed))
    assert [r["action"] for r in report["rows"]] == ["update"] and report["saved"] == 1
    row = next(r for r in _rows(client, admin, "medicines") if r["values"]["item_code"] == "IMP-001")
    assert row["values"]["name"] == "Invented Cream One Plus"
    assert row["values"]["last_purchase_rate"] == "130.00"
    # A blank cell leaves the stored value unchanged.
    assert row["values"]["kind"] == "medicine"


def test_ac2_a_repeated_save_with_the_same_request_id_saves_once(client, admin, db):
    data = _xlsx(["Name", "Discount %"], [["Invented Corporate One", 10]])
    key = uuid.uuid4().hex
    first = _report(_save(client, admin, "corporate-discounts", data, key=key))
    second = _save(client, admin, "corporate-discounts", data, key=key)
    assert second.status_code == 200 and second.json() == first
    assert second.headers.get("Idempotent-Replay") == "true"
    assert len(_rows(client, admin, "corporate-discounts")) == 1
    r = _save(client, admin, "corporate-discounts", _xlsx(["Name"], [["Other"]]), key=key)
    assert r.status_code == 409 and r.json()["error"]["code"] == "idempotency_key_reused"


def test_ac2_save_needs_a_request_id(client, admin):
    data = _xlsx(["Name"], [["Invented Gender"]])
    r = client.post(f"{API}/genders/import/save", headers=admin, files=_files(data))
    assert r.status_code == 400 and r.json()["error"]["code"] == "idempotency_key_required"


def test_ac2_rows_repeated_inside_the_file_and_empty_rows(client, admin):
    data = _xlsx(
        ["Name", "Code"],
        [["Invented Mode A", "IMA"], [None, None], ["Invented Mode B", "ima"], ["Invented Mode A", "IMC"]],
    )
    report = _report(_preview(client, admin, "payment-modes", data))
    rows = report["rows"]
    assert [r["row"] for r in rows] == [2, 4, 5]  # the empty row is skipped
    assert rows[0]["errors"] == []
    assert _errors(rows[1]) == {"code": "duplicate_in_file"}
    assert _errors(rows[2]) == {"name": "duplicate_value"}


def test_ac2_every_rule_of_the_screen_applies(client, admin):
    data = _xlsx(
        ["Name", "CGST %", "SGST %", "Valid from", "Valid to", "Cess"],
        [
            ["Invented GST 5", 2.5, 2.5, "2026-04-01", None, "no"],
            [None, 9, 9, None, None, None],
            ["Invented GST 300", 150, 9, None, None, None],
            ["Invented GST bad dates", 9, 9, "2026-05-01", "2026-04-01", None],
            ["Invented GST text", "nine", 9, None, None, "maybe"],
        ],
    )
    rows = _report(_preview(client, admin, "tax-rates", data))["rows"]
    assert rows[0]["errors"] == []
    assert _errors(rows[1]) == {"name": "required"}
    assert _errors(rows[2]) == {"cgst_pct": "out_of_range"}
    assert _errors(rows[3]) == {"valid_to": "invalid_dates"}
    assert _errors(rows[4]) == {"cgst_pct": "invalid_value", "is_cess": "invalid_value"}


def test_ac2_medicine_without_an_item_code_takes_the_next_number_and_a_repeat_adds_nothing(client, admin):
    """Review F3 (PRD req. 9): a blank item code is matched by name, so a repeat updates."""
    data = _xlsx(["Item code", "Name", "Last purchase rate"], [[None, "Invented Lotion", 40]])
    report = _report(_save(client, admin, "medicines", data))
    assert report["saved"] == 1 and [r["action"] for r in report["rows"]] == ["add"]
    (row,) = _rows(client, admin, "medicines")
    code = row["values"]["item_code"]
    assert code
    again = _report(_save(client, admin, "medicines", data))
    assert again["counts"]["add"] == 0 and [r["action"] for r in again["rows"]] == ["unchanged"]
    changed = _xlsx(["Item code", "Name", "Last purchase rate"], [[None, "INVENTED LOTION", 45]])
    report = _report(_save(client, admin, "medicines", changed))
    assert [r["action"] for r in report["rows"]] == ["update"]
    (row,) = _rows(client, admin, "medicines")
    assert row["values"]["item_code"] == code and row["values"]["last_purchase_rate"] == "45.00"
    assert row["values"]["name"] == "Invented Lotion"


def test_ac2_a_blank_item_code_matching_several_medicines_is_ambiguous(client, admin):
    _made(client, admin, "medicines", {"item_code": "AMB-1", "name": "Invented Twin Gel"})
    _made(client, admin, "medicines", {"item_code": "AMB-2", "name": "Invented Twin Gel"})
    data = _xlsx(["Item code", "Name"], [[None, "invented twin gel"]])
    report = _report(_save(client, admin, "medicines", data))
    assert _errors(report["rows"][0]) == {"name": "ambiguous_match"} and report["saved"] == 0
    assert len(_rows(client, admin, "medicines")) == 2


def test_ac2_bill_category_import_creates_its_series(client, admin, db, world):
    from app.modules.settings.models import NumberSeries

    data = _xlsx(["Name", "Code"], [["Invented Laser Bills", "LSR"]])
    assert _report(_save(client, admin, "bill-categories", data))["saved"] == 1
    keys = set(
        db.scalars(select(NumberSeries.key).where(NumberSeries.organisation_id == world.organisation.id))
    )
    assert "bill.LSR" in keys
    # A row is matched on its code: another code with the same name is a new value, refused as a
    # duplicate name; the code of a bill category is never taken over.
    data = _xlsx(["Name", "Code"], [["Invented Laser Bills", "LSR2"]])
    row = _report(_preview(client, admin, "bill-categories", data))["rows"][0]
    assert row["action"] == "add" and _errors(row) == {"name": "duplicate_value"}


# --- AC3: matching, locked values, inactive references ------------------------------------------


def test_ac3_matching_by_code_then_by_name(client, admin):
    _report(_save(client, admin, "payment-modes", _xlsx(["Name", "Code"], [["Invented UPI", "UPI"]])))
    report = _report(
        _save(client, admin, "payment-modes", _xlsx(["Name", "Code"], [["Invented UPI Pay", "upi"]]))
    )
    assert [r["action"] for r in report["rows"]] == ["update"]
    modes = {r["values"]["code"]: r["values"]["name"] for r in _rows(client, admin, "payment-modes")}
    assert modes["UPI"] == "Invented UPI Pay"
    # A row without a code matches by name; a value without a code gets one.
    _report(_save(client, admin, "payment-modes", _xlsx(["Name"], [["Invented Card"]])))
    report = _report(
        _save(client, admin, "payment-modes", _xlsx(["Name", "Code"], [["invented card", "CRD"]]))
    )
    assert [r["action"] for r in report["rows"]] == ["update"]
    names = {r["values"]["name"]: r["values"]["code"] for r in _rows(client, admin, "payment-modes")}
    assert names["Invented Card"] == "CRD"  # the name it matched on keeps its stored spelling
    assert len(_rows(client, admin, "payment-modes")) == 3  # with the locked Cash


def test_ac3_matching_by_name_where_the_master_has_no_code(client, admin):
    _report(
        _save(client, admin, "corporate-discounts", _xlsx(["Name", "Discount %"], [["Invented Corp", 10]]))
    )
    report = _report(
        _save(client, admin, "corporate-discounts", _xlsx(["Name", "Discount %"], [["INVENTED CORP", 12.5]]))
    )
    assert [r["action"] for r in report["rows"]] == ["update"]
    (row,) = _rows(client, admin, "corporate-discounts")
    assert row["values"]["percent"] == "12.500"


def test_ac3_an_inactive_row_is_updated_and_stays_inactive(client, admin):
    row = _made(client, admin, "genders", {"name": "Invented Gender Q"})
    client.post(f"{API}/genders/{row['id']}/deactivate", headers=admin, json={"version": row["version"]})
    data = _xlsx(["Name", "Order"], [["Invented Gender Q", 4]])
    assert [r["action"] for r in _report(_save(client, admin, "genders", data))["rows"]] == ["update"]
    (stored,) = _rows(client, admin, "genders")
    assert stored["is_active"] is False and stored["values"]["sort_order"] == 4


def test_ac3_a_locked_value_cannot_be_renamed_by_import(client, admin, db):
    from app.modules.masters.models.lists import PaymentMode

    # A locked value taken over with the code the clinic had typed for it.
    (cash,) = _rows(client, admin, "payment-modes")
    db.get(PaymentMode, cash["id"]).code = "CSH"
    db.flush()
    data = _xlsx(["Name", "Code"], [["Invented Cash Rename", "CSH"], ["CASH", None]])
    report = _report(_save(client, admin, "payment-modes", data))
    renamed, same = report["rows"]
    assert renamed["action"] == "update" and _errors(renamed) == {"name": "locked_value"}
    # The same name in another case is the same value: nothing to change.
    assert same["action"] == "unchanged" and same["errors"] == []
    assert report["saved"] == 0
    (cash,) = _rows(client, admin, "payment-modes")
    assert cash["values"]["name"] == "Cash" and cash["locked"] is True
    # A locked value without a code cannot be given one by import either.
    db.get(PaymentMode, cash["id"]).code = None
    db.flush()
    row = _report(_preview(client, admin, "payment-modes", _xlsx(["Name", "Code"], [["Cash", "CSH2"]])))
    assert _errors(row["rows"][0]) == {"code": "locked_value"}


def test_ac3_an_inactive_reference_is_refused_for_a_new_row_and_kept_on_an_old_one(client, admin):
    category = _made(client, admin, "item-categories", {"name": "Invented Old Category"})
    _made(client, admin, "medicines", {"item_code": "OLD-1", "name": "Invented Old Item",
                                       "item_category_id": category["id"]})  # fmt: skip
    client.post(
        f"{API}/item-categories/{category['id']}/deactivate",
        headers=admin,
        json={"version": category["version"]},
    )
    data = _xlsx(
        ["Item code", "Name", "Category"],
        [
            ["OLD-1", "Invented Old Item", "Invented Old Category"],
            ["NEW-1", "Invented New Item", "invented old category"],
        ],
    )
    rows = _report(_preview(client, admin, "medicines", data))["rows"]
    assert rows[0]["action"] == "unchanged" and rows[0]["errors"] == []
    assert rows[1]["action"] == "add" and _errors(rows[1]) == {"item_category_id": "inactive_reference"}


def test_ac3_references_by_name_or_code(client, admin):
    _made(client, admin, "units", {"name": "Invented Tube", "code": "TUB"})
    data = _xlsx(
        ["Item code", "Name", "Sale unit", "Purchase unit"],
        [["REF-1", "Invented Gel", "tub", "INVENTED TUBE"]],
    )
    report = _report(_save(client, admin, "medicines", data))
    assert report["saved"] == 1, report
    (row,) = _rows(client, admin, "medicines")
    assert row["values"]["sale_unit_id"] == row["values"]["purchase_unit_id"] is not None


# --- AC4: unsafe files --------------------------------------------------------------------------


def _file_error(r) -> str:
    assert r.status_code == 422, (r.status_code, r.text)
    return r.json()["error"]["code"]


def test_ac4_a_formula_cell_is_refused_as_a_row_error(client, admin):
    wb = Workbook()
    ws = wb.active
    ws.title = "Data"
    ws.append(["Name", "Discount %"])
    ws.append(["Invented Formula Corp", "=5+5"])
    ws.append(["Invented Plain Corp", 5])
    out = io.BytesIO()
    wb.save(out)
    report = _report(_save(client, admin, "corporate-discounts", out.getvalue()))
    assert _errors(report["rows"][0]) == {"percent": "formula_not_allowed"}
    assert report["rows"][1]["errors"] == []
    assert [r["values"]["name"] for r in _rows(client, admin, "corporate-discounts")] == [
        "Invented Plain Corp"
    ]


def test_ac4_a_macro_workbook_is_refused(client, admin):
    data = _xlsx(["Name"], [["Invented Gender M"]])
    types = zipfile.ZipFile(io.BytesIO(data)).read("[Content_Types].xml")
    macro_types = types.replace(
        b"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml",
        b"application/vnd.ms-excel.sheet.macroEnabled.main+xml",
    )
    xlsm = _zip_rewrite(data, {"[Content_Types].xml": macro_types}, {"xl/vbaProject.bin": b"\x00" * 64})
    assert _file_error(_preview(client, admin, "genders", xlsm, "invented.xlsm")) == "macro_not_allowed"
    # A macro part hidden in a file named .xlsx is refused too.
    hidden = _zip_rewrite(data, {}, {"xl/vbaProject.bin": b"\x00" * 64})
    assert _file_error(_preview(client, admin, "genders", hidden)) == "macro_not_allowed"
    assert _rows(client, admin, "genders") == []


def test_ac4_a_file_over_the_upload_limit_is_refused(client, admin, world, set_setting):
    set_setting("files.max_upload_mb", 1, organisation_id=world.organisation.id)
    big = _xlsx(["Name"], [["Invented Gender B"]])
    big = _zip_rewrite(big, {}, {"xl/media/padding.bin": os.urandom(1_200_000)})
    assert len(big) > 1024 * 1024
    assert _file_error(_save(client, admin, "genders", big)) == "file_too_large"


def test_ac4_a_file_that_is_not_a_workbook_is_refused(client, admin):
    assert _file_error(_preview(client, admin, "genders", b"Invented,plain,text\n1,2,3\n")) == "invalid_file"
    assert _file_error(_preview(client, admin, "genders", b"")) == "invalid_file"
    # A zip that is not a workbook.
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("readme.txt", "invented")
    assert _file_error(_preview(client, admin, "genders", out.getvalue())) == "invalid_file"


def test_ac4_a_zip_bomb_is_refused(client, admin):
    data = _xlsx(["Name"], [["Invented Gender Z"]])
    bomb = _zip_rewrite(data, {}, {"xl/media/zeros.bin": b"\x00" * (120 * 1024 * 1024)})
    assert len(bomb) < 1024 * 1024
    assert _file_error(_preview(client, admin, "genders", bomb)) == "file_too_large"


def test_ac4_an_entity_expansion_workbook_is_refused(client, admin):
    data = _xlsx(["Name"], [["Invented Gender E"]])
    sheet = zipfile.ZipFile(io.BytesIO(data)).read("xl/worksheets/sheet1.xml").decode()
    entities = (
        '<!DOCTYPE worksheet [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">'
        '<!ENTITY c "&b;&b;&b;&b;&b;&b;&b;&b;&b;&b;"><!ENTITY d "&c;&c;&c;&c;&c;&c;&c;&c;&c;&c;">]>'
    )
    bad = entities + sheet.replace("Invented Gender E", "&d;")
    bomb = _zip_rewrite(data, {"xl/worksheets/sheet1.xml": bad.encode()})
    assert _file_error(_preview(client, admin, "genders", bomb)) == "invalid_file"


def test_ac4_too_many_rows_are_refused(client, admin, monkeypatch):
    from app.modules.masters import excel

    monkeypatch.setattr(excel, "MAX_ROWS", 3)
    data = _xlsx(["Name"], [[f"Invented Gender {n}"] for n in range(4)])
    assert _file_error(_preview(client, admin, "genders", data)) == "too_many_rows"


def test_ac4_an_unknown_column_is_refused(client, admin):
    data = _xlsx(["Name", "Invented column"], [["Invented Gender U", 1]])
    r = _preview(client, admin, "genders", data)
    assert _file_error(r) == "unknown_column"
    assert r.json()["error"]["field"] == "Invented column"


def _patch_central(data: bytes, name: str, *, flag: int | None = None, method: int | None = None) -> bytes:
    """The workbook with the central-directory record of ``name`` flagged encrypted or given an
    unknown compression method."""
    buf = bytearray(data)
    pos, hit = 0, False
    while (pos := buf.find(b"PK\x01\x02", pos)) >= 0:
        size = struct.unpack_from("<H", buf, pos + 28)[0]
        if bytes(buf[pos + 46 : pos + 46 + size]).decode() == name:
            if flag is not None:
                struct.pack_into("<H", buf, pos + 8, struct.unpack_from("<H", buf, pos + 8)[0] | flag)
            if method is not None:
                struct.pack_into("<H", buf, pos + 10, method)
            hit = True
        pos += 4
    assert hit
    return bytes(buf)


@pytest.mark.parametrize("part", ["[Content_Types].xml", "xl/worksheets/sheet1.xml"])
@pytest.mark.parametrize("change", [{"flag": 0x1}, {"method": 99}], ids=["encrypted", "unknown-method"])
def test_ac4_an_encrypted_or_unreadable_part_is_refused(client, admin, part, change):
    """Review F1: every failure reading the container is 422 invalid_file, never a server error."""
    data = _patch_central(_xlsx(["Name"], [["Invented Gender X"]]), part, **change)
    r = _preview(client, admin, "genders", data)
    assert _file_error(r) == "invalid_file" and r.json()["error"]["field"] == "file"


def test_ac4_a_sheet_wider_than_the_column_limit_is_refused_quickly(client, admin):
    """Review F4: a header at column XFD would make every row 16384 cells wide."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Data"
    ws.cell(row=1, column=16384, value="Name")
    for n in range(2, 2002):
        ws.cell(row=n, column=1, value=f"Invented filler {n}")
    out = io.BytesIO()
    wb.save(out)
    started = time.monotonic()
    r = _preview(client, admin, "genders", out.getvalue())
    assert _file_error(r) == "too_many_columns"
    assert time.monotonic() - started < 5


# --- AC5: setting, permission, audit ------------------------------------------------------------


def test_ac5_the_setting_off_answers_409(client, admin, world, set_setting):
    set_setting("masters.excel_import", False, organisation_id=world.organisation.id)
    data = _xlsx(["Name"], [["Invented Gender S"]])
    for r in (
        client.get(f"{API}/genders/import/template", headers=admin),
        _preview(client, admin, "genders", data),
        _save(client, admin, "genders", data),
    ):
        assert r.status_code == 409 and r.json()["error"]["code"] == "import_disabled", r.text
    assert _rows(client, admin, "genders") == []


def test_ac5_a_user_without_the_masters_manage_permission_is_refused(client, db, world):
    manager = sign_in(client, _role_user(db, world, "manager", "orga.importmanager", 91).username)
    data = _xlsx(["Name"], [["Invented Gender P"]])
    for r in (
        client.get(f"{API}/genders/import/template", headers=manager),
        _preview(client, manager, "genders", data),
        _save(client, manager, "genders", data),
    ):
        assert r.status_code == 403, r.text
    pharmacist = sign_in(client, _role_user(db, world, "pharmacist", "orga.importpharmacist", 92).username)
    rate = _xlsx(["Name", "CGST %", "SGST %"], [["Invented Tax", 9, 9]])
    assert _save(client, pharmacist, "tax-rates", rate).status_code == 403
    assert (
        _preview(client, pharmacist, "gst-rates", _xlsx(["Name", "Percent"], [["Invented 7", 7]])).status_code
        == 403
    )
    medicine = _xlsx(["Item code", "Name"], [["PH-1", "Invented Syrup"]])
    assert _report(_save(client, pharmacist, "medicines", medicine))["saved"] == 1


def test_ac5_unknown_master_answers_404(client, admin):
    assert client.get(f"{API}/invented-master/import/template", headers=admin).status_code == 404


def test_ac5_the_import_is_audited(client, admin, db, world):
    data = _xlsx(["Name", "Discount %"], [["Invented Audit Corp", 7], ["Invented Bad Corp", 700]])
    report = _report(_save(client, admin, "corporate-discounts", data, name="invented-audit.xlsx"))
    events = db.scalars(select(AuditLog).where(AuditLog.action == "masters.import")).all()
    assert len(events) == 1
    event = events[0]
    assert event.organisation_id == world.organisation.id
    assert event.user_id == world.users["admin"].id
    import hashlib

    assert event.after == {
        "master": "corporate-discounts",
        "file_name": "invented-audit.xlsx",
        "sha256": hashlib.sha256(data).hexdigest(),
        "rows": 2,
        "added": 1,
        "updated": 0,
        "unchanged": 0,
        "skipped": 1,
    }
    assert report["saved"] == 1
    # The saved row is audited by the hook, like a change on the screen.
    row_events = db.scalars(
        select(AuditLog).where(AuditLog.table_name == "corporate_discount", AuditLog.action == "insert")
    ).all()
    assert len(row_events) == 1
    # A preview records nothing.
    _report(_preview(client, admin, "corporate-discounts", data))
    assert (
        db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "masters.import")) == 1
    )


# --- Whole numbers out of range (review F2) ------------------------------------------------------


def test_a_whole_number_beyond_the_column_range_is_a_row_error(client, admin):
    data = _xlsx(
        ["Code", "Name", "Type", "Sessions"],
        [["INVX2", "Invented Peel Y", "medical", 3], ["INVX3", "Invented Peel Z", "medical", 10**12]],
    )
    rows = _report(_preview(client, admin, "treatments", data))["rows"]
    assert rows[0]["errors"] == [] and _errors(rows[1]) == {"default_sessions": "out_of_range"}
    report = _report(_save(client, admin, "treatments", data))
    assert report["saved"] == 1 and report["skipped"] == 1
    assert [r["values"]["code"] for r in _rows(client, admin, "treatments")] == ["INVX2"]


def test_the_api_refuses_a_whole_number_beyond_the_column_range(client, admin):
    r = client.post(
        f"{API}/treatments",
        headers={**admin, **_key()},
        json={"name": "Invented Peel API", "clinical_type": "medical", "default_sessions": 10**12},
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "out_of_range", r.text


def test_an_unexpected_database_error_on_a_row_keeps_the_other_rows(client, admin, monkeypatch):
    from sqlalchemy.exc import DataError

    from app.modules.masters import excel

    original = excel.MasterImporter.process

    def process(self, db, actor, number, cells, formulas):
        if cells.get("name") == "Invented Boom":
            raise DataError("INSERT", {}, Exception("invented database failure"))
        return original(self, db, actor, number, cells, formulas)

    monkeypatch.setattr(excel.MasterImporter, "process", process)
    data = _xlsx(["Name"], [["Invented Calm"], ["Invented Boom"], ["Invented Quiet"]])
    report = _report(_save(client, admin, "genders", data))
    assert report["saved"] == 2 and report["skipped"] == 1
    assert report["rows"][1]["errors"][0]["code"] == "row_not_saved"
    assert sorted(r["values"]["name"] for r in _rows(client, admin, "genders")) == [
        "Invented Calm",
        "Invented Quiet",
    ]


# --- Treatments with rate columns ---------------------------------------------------------------


def test_treatment_rate_columns_add_a_dated_rate(client, admin, db, world):
    today = _today(db, world)
    later = today + timedelta(days=30)
    headers = ["Code", "Name", "Type", "Rate", "Rate from"]
    first = _xlsx(headers, [["TRT-1", "Invented Peel", "cosmetic", 1500, None]])
    assert _report(_save(client, admin, "treatments", first))["saved"] == 1
    (treatment,) = _rows(client, admin, "treatments")
    rates = db.scalars(
        select(ProcedureRate).where(ProcedureRate.procedure_master_id == treatment["id"])
    ).all()
    assert [(r.amount, r.effective_from) for r in rates] == [(Decimal("1500.00"), today)]

    # The same rate again changes nothing.
    again = _report(_save(client, admin, "treatments", first))
    assert [r["action"] for r in again["rows"]] == ["unchanged"]
    # A new rate from a later date is added; the earlier one stays for earlier dates.
    report = _report(
        _save(
            client, admin, "treatments", _xlsx(headers, [["TRT-1", "Invented Peel", "cosmetic", 1650, later]])
        )
    )
    assert [r["action"] for r in report["rows"]] == ["update"]
    from app.modules.masters.treatments import rate_on

    assert rate_on(db, treatment["id"], today).amount == Decimal("1500.00")
    assert rate_on(db, treatment["id"], later).amount == Decimal("1650.00")
    # A rate dated in the past is refused, as on the screen.
    past = _xlsx(headers, [["TRT-1", "Invented Peel", "cosmetic", 1400, today - timedelta(days=1)]])
    row = _report(_preview(client, admin, "treatments", past))["rows"][0]
    assert _errors(row) == {"rate_from": "rate_in_past"}
    # A date without a rate is refused.
    row = _report(
        _preview(
            client, admin, "treatments", _xlsx(headers, [["TRT-1", "Invented Peel", "cosmetic", None, later]])
        )
    )["rows"][0]
    assert _errors(row) == {"rate": "required"}
    assert db.scalar(select(func.count()).select_from(ProcedureRate)) == 2


def test_a_rate_field_of_another_master_is_its_own_value(client, admin):
    """Investigations have a field "Rate": it is stored on the investigation, not as a dated rate."""
    data = _xlsx(["Name", "Cost", "Rate"], [["Invented Patch Test", 150, 400]])
    assert _report(_save(client, admin, "investigations", data))["saved"] == 1
    (row,) = _rows(client, admin, "investigations")
    assert row["values"]["rate"] == "400.00" and row["values"]["cost"] == "150.00"


def test_treatment_import_takes_its_category_defaults(client, admin):
    _made(client, admin, "treatment-categories", {"name": "Invented Lasers", "default_sessions": 6,
                                                  "consent_required": True})  # fmt: skip
    data = _xlsx(
        ["Code", "Name", "Type", "Category"], [["TRT-9", "Invented Laser", "medical", "Invented Lasers"]]
    )
    assert _report(_save(client, admin, "treatments", data))["saved"] == 1
    (row,) = _rows(client, admin, "treatments")
    assert row["values"]["default_sessions"] == 6 and row["values"]["consent_required"] is True


# --- Doctor timings -----------------------------------------------------------------------------


def _doctor_at(client, admin, branch_ids, name="Dr Invented Timing") -> dict:
    doctor = _made(client, admin, "doctors", {"name": name})
    r = client.put(
        f"{API}/doctors/{doctor['id']}/branches",
        headers=admin,
        json={"version": doctor["version"], "branch_ids": branch_ids},
    )
    assert r.status_code == 200, r.text
    return doctor


def test_doctor_timings_import(client, admin, db, world):
    b1, b2 = world.branches
    doctor = _doctor_at(client, admin, [b1.id])
    rows = [
        ["Dr Invented Timing", b1.code, 0, "09:00", "13:00", 15, "11:00", "11:15", None, None],
        ["dr invented timing", b1.code.lower(), "Tuesday", "14:00", "18:00", None, None, None, None, None],
    ]
    report = _report(_save(client, admin, "doctor-timings", _xlsx(TIMINGS_HEADERS, rows)))
    assert [r["action"] for r in report["rows"]] == ["add", "add"] and report["saved"] == 2

    def stored():
        return db.scalars(
            select(DoctorSchedule)
            .where(DoctorSchedule.doctor_id == doctor["id"], DoctorSchedule.is_active.is_(True))
            .order_by(DoctorSchedule.weekday)
        ).all()

    assert [
        (s.weekday, s.start_time.isoformat(), s.end_time.isoformat(), s.slot_minutes) for s in stored()
    ] == [
        (0, "09:00:00", "13:00:00", 15),
        (1, "14:00:00", "18:00:00", None),
    ]
    # The same file again changes nothing; a new end updates the matched row.
    again = _report(_save(client, admin, "doctor-timings", _xlsx(TIMINGS_HEADERS, rows)))
    assert [r["action"] for r in again["rows"]] == ["unchanged", "unchanged"]
    rows[1][4] = "19:00"
    report = _report(_save(client, admin, "doctor-timings", _xlsx(TIMINGS_HEADERS, rows)))
    assert [r["action"] for r in report["rows"]] == ["unchanged", "update"]
    assert len(stored()) == 2 and stored()[1].end_time.isoformat() == "19:00:00"

    bad = [
        ["Dr Invented Timing", b1.code, 0, "12:00", "15:00", None, None, None, None, None],  # overlaps
        ["Dr Invented Timing", b2.code, 2, "09:00", "12:00", None, None, None, None, None],  # not linked
        ["Dr Invented Timing", b1.code, 3, "09:00", "12:00", None, "13:00", "13:30", None, None],  # break
        ["Dr Nobody Invented", b1.code, 4, "09:00", "12:00", None, None, None, None, None],
        ["Dr Invented Timing", "NOPE", 4, "09:00", "12:00", None, None, None, None, None],
        ["Dr Invented Timing", b1.code, 9, "09:00", "12:00", None, None, None, None, None],
    ]
    rows_out = _report(_preview(client, admin, "doctor-timings", _xlsx(TIMINGS_HEADERS, bad)))["rows"]
    codes = [{e["code"] for e in r["errors"]} for r in rows_out]
    assert codes == [
        {"schedule_overlap"},
        {"branch_not_linked"},
        {"break_outside"},
        {"unknown_reference"},
        {"unknown_reference"},
        {"invalid_value"},
    ]


def test_doctor_timings_at_another_organisations_branch_are_unknown(client, admin, db, world, other_world):
    _doctor_at(client, admin, [world.branches[0].id])
    foreign_branch = other_world.branches[0]
    foreign_branch.code = "ZB9"
    db.flush()
    row = ["Dr Invented Timing", "ZB9", 0, "09:00", "10:00", None, None, None, None, None]
    result = _report(_save(client, admin, "doctor-timings", _xlsx(TIMINGS_HEADERS, [row])))["rows"][0]
    assert _errors(result) == {"branch": "unknown_reference"}
    assert db.scalar(select(func.count()).select_from(DoctorSchedule)) == 0


def test_doctor_timings_import_needs_the_doctor_manage_permission(client, db, world):
    pharmacist = sign_in(client, _role_user(db, world, "pharmacist", "orga.timingpharmacist", 93).username)
    data = _xlsx(TIMINGS_HEADERS, [])
    assert _preview(client, pharmacist, "doctor-timings", data).status_code == 403


# --- One bounded parse, one matching rule, a row backstop (review 7780934360; TL record 7780976481)
# The cases are derived from the catalogue, so a new master is covered without a new test.

BAD_NUMBERS = [2**31, -(2**31) - 1, 2**63, 10**20, 1e20, "\u00b2", "\u0661\u0662", True]
BAD_IDS = ["2^31", "-2^31-1", "2^63", "10^20", "1e20", "superscript", "arabic-indic", "true"]
_NUMERIC = ("int", "ref", "file")


def _numeric_fields(mdef, *, importable: bool):
    return [f for f in mdef.fields if f.type in _NUMERIC and (f.importable or not importable)]


def _valid_values(mdef, n: int, *, importable: bool) -> dict:
    """The required fields of a valid new row, invented and distinct for ``n``."""
    values = {}
    for f in mdef.fields:
        if not f.required or (importable and not f.importable):
            continue
        if f.type == "text":
            values[f.name] = f"Invented {mdef.key} {n}"
        elif f.type == "code":
            values[f.name] = f"IC{n}"
        elif f.type == "choice":
            values[f.name] = f.choices[0]
        elif f.type in ("money", "rate", "quantity"):
            values[f.name] = str(n % 50 + 1)
        else:  # pragma: no cover - the catalogue has no other required type
            raise AssertionError(f"{mdef.key}.{f.name}: no invented value for {f.type}")
    return values


NUMERIC_MASTERS = sorted(k for k, m in MASTERS.items() if _numeric_fields(m, importable=True))
API_NUMERIC_MASTERS = sorted(k for k, m in MASTERS.items() if _numeric_fields(m, importable=False))


@pytest.mark.parametrize("master", API_NUMERIC_MASTERS)
def test_o1_api_create_refuses_every_bad_number_or_id(master, client, admin):
    mdef = MASTERS[master]
    n = 1000
    for fdef in _numeric_fields(mdef, importable=False):
        for value, label in zip(BAD_NUMBERS, BAD_IDS, strict=True):
            n += 1
            body = {**_valid_values(mdef, n, importable=False), fdef.name: value}
            r = client.post(f"{API}/{master}", headers={**admin, **_key()}, json=body)
            assert 400 <= r.status_code < 500, (master, fdef.name, label, r.status_code, r.text)


@pytest.mark.parametrize("master", NUMERIC_MASTERS)
def test_o1_import_refuses_every_bad_number_or_id_and_keeps_the_valid_row(master, client, admin):
    mdef = MASTERS[master]
    fields = _numeric_fields(mdef, importable=True)
    required = list(_valid_values(mdef, 0, importable=True))
    names = required + [f.name for f in fields if f.name not in required]
    headers = [mdef.field_map[name].label for name in names]
    rows, n = [], 2000
    valid = _valid_values(mdef, n, importable=True)
    rows.append([valid.get(name) for name in names])
    for fdef in fields:
        for value in BAD_NUMBERS:
            n += 1
            row = {**_valid_values(mdef, n, importable=True), fdef.name: value}
            rows.append([row.get(name) for name in names])
    data = _xlsx(headers, rows)
    preview = _report(_preview(client, admin, master, data))
    assert preview["rows"][0]["errors"] == [], preview["rows"][0]
    bad = preview["rows"][1:]
    assert all(r["errors"] for r in bad), [r for r in bad if not r["errors"]]
    report = _report(_save(client, admin, master, data))
    assert report["saved"] == 1 and report["skipped"] == len(bad), report["counts"]


def test_o1_timings_import_refuses_every_bad_weekday_or_slot(client, admin, world):
    b1 = world.branches[0]
    _doctor_at(client, admin, [b1.id])
    rows = [["Dr Invented Timing", b1.code, 0, "06:00", "07:00", None, None, None, None, None]]
    for value in BAD_NUMBERS:
        rows.append(["Dr Invented Timing", b1.code, value, "08:00", "09:00", None, None, None, None, None])
        rows.append(["Dr Invented Timing", b1.code, 2, "10:00", "11:00", value, None, None, None, None])
    data = _xlsx(TIMINGS_HEADERS, rows)
    preview = _report(_preview(client, admin, "doctor-timings", data))
    assert preview["rows"][0]["errors"] == []
    assert all(r["errors"] for r in preview["rows"][1:]), [r for r in preview["rows"][1:] if not r["errors"]]
    report = _report(_save(client, admin, "doctor-timings", data))
    assert report["saved"] == 1 and report["skipped"] == len(rows) - 1


NON_UNIQUE_KEYS = sorted(
    (k, name)
    for k, m in MASTERS.items()
    for name in dict.fromkeys((*m.match_key, *m.fallback_match))
    if not m.field_map[name].unique
)


@pytest.mark.parametrize(("master", "field_name"), NON_UNIQUE_KEYS)
def test_o3_a_non_unique_key_matching_several_records_is_ambiguous(master, field_name, client, admin):
    mdef = MASTERS[master]
    twin = f"Invented Twin {master}"
    for n in (3001, 3002):
        _made(client, admin, master, {**_valid_values(mdef, n, importable=False), field_name: twin})
    before = _rows(client, admin, master)
    data = _xlsx([mdef.field_map[field_name].label], [[twin.lower()]])
    report = _report(_save(client, admin, master, data))
    assert _errors(report["rows"][0]) == {field_name: "ambiguous_match"}, report["rows"]
    assert report["saved"] == 0
    assert _rows(client, admin, master) == before


def test_o3_the_catalogue_has_non_unique_keys_to_test():
    assert ("suppliers", "name") in NON_UNIQUE_KEYS and ("medicines", "name") in NON_UNIQUE_KEYS


@pytest.mark.parametrize("error", [ValueError, KeyError, RuntimeError, ZeroDivisionError])
def test_o2_any_exception_on_a_row_is_that_rows_error(error, client, admin, monkeypatch, caplog):
    import logging

    from app.modules.masters import excel

    # The in-process alembic upgrade of the test harness (fileConfig) disables loggers that already
    # exist; turn this one back on so the record can be checked (Verify R6).
    monkeypatch.setattr(excel.log, "disabled", False)
    caplog.set_level(logging.WARNING, logger=excel.log.name)
    original = excel.MasterImporter.process

    def process(self, db, actor, number, cells, formulas):
        if cells.get("name") == "Invented Secret Boom":
            raise error("invented failure")
        return original(self, db, actor, number, cells, formulas)

    monkeypatch.setattr(excel.MasterImporter, "process", process)
    data = _xlsx(["Name"], [["Invented Calm"], ["Invented Secret Boom"], ["Invented Quiet"]])
    report = _report(_save(client, admin, "genders", data))
    assert report["saved"] == 2 and report["skipped"] == 1
    assert report["rows"][1]["errors"][0]["code"] == "row_not_saved"
    assert sorted(r["values"]["name"] for r in _rows(client, admin, "genders")) == [
        "Invented Calm",
        "Invented Quiet",
    ]
    records = [r for r in caplog.records if r.name == excel.log.name]
    assert len(records) == 1
    logged = records[0].getMessage()
    assert error.__name__ in logged and "genders" in logged
    # Only the row number, the master and the exception type are logged: no cell content and not
    # the exception's own text.
    assert "Invented Secret Boom" not in caplog.text and "invented failure" not in caplog.text
