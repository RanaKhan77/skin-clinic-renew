"""Print settings and the print header (F-03-T04; REQ-PRT-002, REQ-PRT-003, REQ-PRT-006; PRD #19
req. 10, 12; tech spec #19 req. 10; inv#2, inv#3, inv#9).

AC1 the header resolves field by field (branding: branch, else organisation; contact and licence
fields: always the branch); AC2 a paper size per print of Master PRD §10.1, A4 by default, A5
accepted, anything else 422; AC3 declaration and terms text are settings and nothing of the header
is stored twice; AC4 isolation and permissions. All names, codes and numbers are invented.
"""

import importlib
import io
from types import ModuleType
from typing import Any

import pytest
from PIL import Image

from app.devdata.synthetic import Synthetic
from app.models.base import Base
from app.modules.settings.service import get_setting
from tests.conftest import PASSWORD, sign_in

HEADER = "/api/v1/admin/print/header"
SETTINGS = "/api/v1/admin/settings"
ADMIN = "/api/v1/admin"

# The prints of Master PRD §10.1 (10.1.1 to 10.1.7), each with its own paper size.
SECTION_10_1_PRINTS = {
    "consultation_bill",  # 10.1.1
    "procedure_bill",  # 10.1.2
    "pharmacy_bill",  # 10.1.3
    "consolidated_bill",  # 10.1.4
    "receipt",  # 10.1.5
    "case_sheet",  # 10.1.6
    "package_estimate",  # 10.1.7 package estimate
    "package_receipt",  # 10.1.7 package receipt
    "consent_form",  # 10.1.7
    "refund_note",  # 10.1.7
    "day_close",  # 10.1.7
    "outside_note",  # 10.1.7 outside location consultation note
}


def _printing() -> ModuleType:
    try:
        return importlib.import_module("app.modules.settings.printing")
    except ModuleNotFoundError as exc:  # reported as a failed assertion, not a collection error
        pytest.fail(f"app.modules.settings.printing is missing ({exc})")


def _err(r: Any) -> str:
    return r.json().get("error", {}).get("code", "")


def _png(colour: tuple[int, int, int]) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (16, 16), colour).save(out, format="PNG")
    return out.getvalue()


def _upload_logo(client, headers, colour: tuple[int, int, int]) -> int:
    r = client.post(
        "/api/v1/files",
        headers=headers,
        data={"category": "logo"},
        files={"file": ("logo.png", _png(colour), "image/png")},
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _put_branding(client, headers, url: str, **fields) -> None:
    current = client.get(url, headers=headers)
    assert current.status_code == 200, current.text
    r = client.put(url, headers=headers, json={"version": current.json()["version"], **fields})
    assert r.status_code == 200, r.text


@pytest.fixture
def admin(client, world):
    return sign_in(client, world.users["admin"].username)


@pytest.fixture
def branded(client, admin, world, db, storage):
    """Organisation branding set; branch 1 overrides name, logo and header lines, branch 2 none.
    Each branch has its own contact and licence fields; the organisation has a GSTIN of its own."""
    b1, b2 = world.branches
    org_logo = _upload_logo(client, admin, (10, 10, 10))
    branch_logo = _upload_logo(client, admin, (240, 240, 240))
    _put_branding(
        client, admin, f"{ADMIN}/organisation/branding", display_name="Lotus Grove",
        bill_header_lines="Lotus Grove Aesthetics\nSkin and hair care", logo_file_id=org_logo,
    )  # fmt: skip
    _put_branding(
        client, admin, f"{ADMIN}/branches/{b1.id}/branding", display_name="Lotus Grove Riverside",
        bill_header_lines="Riverside line one\nRiverside line two", logo_file_id=branch_logo,
    )  # fmt: skip
    world.organisation.gstin = "32AAAAA0000A1Z0"
    b1.address, b1.phone, b1.email = "12 Invented Lane, Riverside", "0471 000 1111", "riverside@example.test"
    b1.gstin, b1.drug_licence_numbers = "32BBBBB1111B1Z1", "KL-INV-20B-0001, KL-INV-21B-0001"
    b2.address, b2.phone, b2.email = "7 Sample Road, Hillview", "0471 000 2222", "hillview@example.test"
    b2.gstin, b2.drug_licence_numbers = None, None
    db.flush()
    return {"org_logo": org_logo, "branch_logo": branch_logo}


# --- AC1: the header, field by field --------------------------------------------------------------


def test_header_takes_name_logo_and_header_lines_from_the_branch_when_set(db, world, branded):
    b1 = world.branches[0]
    header = _printing().print_header(db, organisation_id=world.organisation.id, branch_id=b1.id)
    assert header.name == "Lotus Grove Riverside"
    assert header.logo_file_id == branded["branch_logo"]
    assert header.header_lines == ["Riverside line one", "Riverside line two"]
    assert header.address == "12 Invented Lane, Riverside"
    assert header.phone == "0471 000 1111"
    assert header.email == "riverside@example.test"
    assert header.gstin == "32BBBBB1111B1Z1"
    assert header.drug_licence_numbers == "KL-INV-20B-0001, KL-INV-21B-0001"


def test_header_falls_back_to_the_organisation_but_contact_fields_stay_the_branch(db, world, branded):
    b2 = world.branches[1]
    header = _printing().print_header(db, organisation_id=world.organisation.id, branch_id=b2.id)
    assert header.name == "Lotus Grove"
    assert header.logo_file_id == branded["org_logo"]
    assert header.header_lines == ["Lotus Grove Aesthetics", "Skin and hair care"]
    assert header.address == "7 Sample Road, Hillview"
    assert header.phone == "0471 000 2222"
    assert header.email == "hillview@example.test"
    # Always the branch's: the organisation's own GSTIN is not printed in its place.
    assert header.gstin is None
    assert header.drug_licence_numbers is None


def test_a_blank_branch_value_falls_back_to_the_organisation(db, world, branded):
    b1 = world.branches[0]
    b1.display_name, b1.bill_header_lines = "  ", ""
    db.flush()
    header = _printing().print_header(db, organisation_id=world.organisation.id, branch_id=b1.id)
    assert header.name == "Lotus Grove"
    assert header.header_lines == ["Lotus Grove Aesthetics", "Skin and hair care"]
    assert header.logo_file_id == branded["branch_logo"]  # still set on the branch


def test_without_any_branding_the_name_is_the_organisation_name(db, world):
    b1 = world.branches[0]
    header = _printing().print_header(db, organisation_id=world.organisation.id, branch_id=b1.id)
    assert header.name == world.organisation.name
    assert header.logo_file_id is None
    assert header.header_lines == []


def test_a_branding_change_applies_to_the_next_header(client, admin, db, world, branded):
    b2 = world.branches[1]
    _put_branding(client, admin, f"{ADMIN}/branches/{b2.id}/branding", display_name="Lotus Grove Hillview")
    header = _printing().print_header(db, organisation_id=world.organisation.id, branch_id=b2.id)
    assert header.name == "Lotus Grove Hillview"


def test_header_route_returns_the_resolved_header(client, admin, world, branded):
    b1, b2 = world.branches
    r = client.get(HEADER, headers=admin, params={"branch_id": b1.id})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["branch_id"] == b1.id
    assert body["name"] == "Lotus Grove Riverside"
    assert body["logo_file_id"] == branded["branch_logo"]
    assert body["header_lines"] == ["Riverside line one", "Riverside line two"]
    assert body["address"] == "12 Invented Lane, Riverside"
    assert body["phone"] == "0471 000 1111"
    assert body["email"] == "riverside@example.test"
    assert body["gstin"] == "32BBBBB1111B1Z1"
    assert body["drug_licence_numbers"] == "KL-INV-20B-0001, KL-INV-21B-0001"
    r = client.get(HEADER, headers=admin, params={"branch_id": b2.id})
    assert r.status_code == 200 and r.json()["name"] == "Lotus Grove"


def test_header_route_needs_a_branch(client, admin):
    assert client.get(HEADER, headers=admin).status_code == 422


# --- AC2: a paper size per print ------------------------------------------------------------------


def test_every_print_of_section_10_1_has_a_paper_size_setting_defaulting_to_a4(db, world):
    from app.modules.settings.catalogue import CATALOGUE

    paper_keys = {k.removeprefix("print.paper.") for k in CATALOGUE if k.startswith("print.paper.")}
    assert paper_keys == SECTION_10_1_PRINTS
    printing = _printing()
    for code in sorted(SECTION_10_1_PRINTS):
        entry = CATALOGUE[f"print.paper.{code}"]
        assert entry.scope == "organisation" and entry.stage == "built", code
        assert entry.type == "choice" and set(entry.choices or ()) == {"A4", "A5"}, code
        assert entry.default == "A4", code
        assert printing.paper_size(db, world.organisation.id, code) == "A4", code


def test_a5_is_accepted_for_every_print(client, admin, db, world):
    printing = _printing()
    for code in sorted(SECTION_10_1_PRINTS):
        r = client.put(f"{SETTINGS}/print.paper.{code}", headers=admin, json={"value": "A5", "version": None})
        assert r.status_code == 200, (code, r.text)
        assert printing.paper_size(db, world.organisation.id, code) == "A5", code


def test_any_other_paper_size_is_refused(client, admin, db, world):
    for code in ("consultation_bill", "pharmacy_bill", "package_estimate", "outside_note"):
        for value in ("A3", "a5", "Letter", "", 5, None):
            r = client.put(
                f"{SETTINGS}/print.paper.{code}", headers=admin, json={"value": value, "version": None}
            )
            assert r.status_code == 422 and _err(r) == "setting_invalid", (code, value, r.status_code, r.text)
        assert _printing().paper_size(db, world.organisation.id, code) == "A4"


def test_paper_size_of_an_unknown_print_raises(db, world):
    with pytest.raises(KeyError):
        _printing().paper_size(db, world.organisation.id, "lab_report")


def test_paper_size_is_per_organisation(client, admin, db, world, other_world):
    r = client.put(
        f"{SETTINGS}/print.paper.pharmacy_bill", headers=admin, json={"value": "A5", "version": None}
    )
    assert r.status_code == 200, r.text
    printing = _printing()
    assert printing.paper_size(db, world.organisation.id, "pharmacy_bill") == "A5"
    assert printing.paper_size(db, other_world.organisation.id, "pharmacy_bill") == "A4"


# --- AC3: declaration and terms text are settings; nothing stored twice ----------------------------


def test_declaration_and_terms_are_organisation_text_settings(client, admin, db, world, other_world):
    from app.modules.settings.catalogue import CATALOGUE

    org = world.organisation.id
    for key in ("print.declaration_text", "print.terms_text"):
        entry = CATALOGUE[key]
        assert (entry.type, entry.scope, entry.stage, entry.default) == (
            "text",
            "organisation",
            "built",
            None,
        )
    texts = _printing().footer_texts(db, org)
    assert (texts.declaration, texts.terms) == (None, None)
    for key, value in (
        ("print.declaration_text", "We declare that this bill shows the actual price of the goods."),
        ("print.terms_text", "Goods once sold will not be taken back."),
    ):
        r = client.put(f"{SETTINGS}/{key}", headers=admin, json={"value": value, "version": None})
        assert r.status_code == 200, r.text
        assert get_setting(key, organisation_id=org, db=db) == value
    texts = _printing().footer_texts(db, org)
    assert texts.declaration == "We declare that this bill shows the actual price of the goods."
    assert texts.terms == "Goods once sold will not be taken back."
    other = _printing().footer_texts(db, other_world.organisation.id)
    assert (other.declaration, other.terms) == (None, None)


def test_nothing_of_the_header_is_stored_twice():
    """No print table and no copy of a header field: the header reads F-02's columns and the
    settings registry only (decided in definition)."""
    tables = set(Base.metadata.tables)
    # F-11 (tech spec #95 decisions 9 and 16): ``document_print`` records who printed which copy and
    # holds no header field; it is the only table allowed here.
    assert not {t for t in tables if "print" in t} - {"document_print"}, "a print table was added"
    header_fields = {"bill_header_lines", "drug_licence_numbers", "logo_file_id", "display_name"}
    owners = {
        t: {c.name for c in table.columns} & header_fields
        for t, table in Base.metadata.tables.items()
        if {c.name for c in table.columns} & header_fields
    }
    assert set(owners) == {"organisation", "branch"}, owners
    for table in Base.metadata.tables.values():
        names = {c.name for c in table.columns}
        assert not {n for n in names if "paper" in n or "declaration" in n or n.startswith("terms")}, (
            table.name
        )


# --- AC4: isolation and permissions (adversarial) ------------------------------------------------


def test_another_organisations_branch_answers_404(client, admin, db, other_world):
    foreign = other_world.branches[0]
    foreign.address = "ZETA invented address"
    db.flush()
    r = client.get(HEADER, headers=admin, params={"branch_id": foreign.id})
    assert r.status_code == 404, r.text
    assert "ZETA" not in r.text and other_world.organisation.name not in r.text


def test_an_unknown_branch_answers_404(client, admin):
    assert client.get(HEADER, headers=admin, params={"branch_id": 987654321}).status_code == 404


def test_print_header_of_another_organisations_branch_raises_not_found(db, world, other_world):
    from app.core.errors import NotFound

    with pytest.raises(NotFound):
        _printing().print_header(
            db, organisation_id=world.organisation.id, branch_id=other_world.branches[0].id
        )


def test_an_invisible_branch_answers_404(client, db, world):
    one, other = world.branches
    gen = Synthetic(db, seed=31)
    role = gen.role(world.organisation, "print_viewer", ["admin.settings.view"])
    gen.user(world.organisation, "print.viewer", PASSWORD, roles=[role], branches=[one])
    viewer = sign_in(client, "print.viewer")
    assert client.get(HEADER, headers=viewer, params={"branch_id": one.id}).status_code == 200
    assert client.get(HEADER, headers=viewer, params={"branch_id": other.id}).status_code == 404


def test_without_admin_settings_view_the_route_answers_403(client, world):
    b1 = world.branches[0]
    desk = sign_in(client, world.users[f"desk_{b1.code}"].username)
    assert client.get(HEADER, headers=desk, params={"branch_id": b1.id}).status_code == 403
