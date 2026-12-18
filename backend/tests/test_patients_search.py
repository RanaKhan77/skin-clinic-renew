"""Patient search, the duplicate check and the read side (F-06-T1; task #45 AC3, AC4; PRD #44
req. 1, 2, 3, 9, 12; REQ-REG-001, REQ-REG-005, BR-REG-005, BR-REG-006, REQ-LOC-007; tech spec #44
§Architecture, §Contracts routes, §Security; inv#2, inv#3, inv#8, inv#12).

End to end through the API. Patients and visits are written directly here (registration is
F-06-T2). Every name, number and mobile is invented (inv#8).
"""

import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.permissions import DEFAULT_ROLES, MODULE_TITLES, PERMISSIONS
from app.devdata.synthetic import Synthetic, SyntheticWorld
from app.main import create_app
from app.modules.access.models import AppUser
from app.modules.files.models import StoredFile
from app.modules.masters.models.doctors import Doctor
from app.modules.masters.models.lists import Gender
from app.modules.org.models import Branch, Department
from app.modules.patients.models import Patient, PatientDocument, PatientLedger, Visit
from tests.conftest import PASSWORD, sign_in

API = "/api/v1"
SEARCH = f"{API}/patients/search"
DUPLICATES = f"{API}/patients/duplicates"
OPTIONS = f"{API}/reception/options"

# Invented values; a log line must never carry them (AC4).
SECRET_NAME = "Zephyrine Quillfeather"
SECRET_MOBILE = "+919000077123"


# --- Helpers -------------------------------------------------------------------------------------


def _patient(
    db: Session,
    branch: Branch,
    number: str,
    name: str,
    mobile: str | None = None,
    *,
    dob: date | None = None,
    estimated: bool = False,
    gender_id: int | None = None,
    **extra,
) -> Patient:
    row = Patient(
        organisation_id=branch.organisation_id,
        branch_id=branch.id,
        patient_number=number,
        full_name=name,
        mobile=mobile,
        date_of_birth=dob,
        dob_is_estimated=estimated,
        gender_id=gender_id,
        **extra,
    )
    db.add(row)
    db.flush()
    return row


def _visit(
    db: Session,
    patient: Patient,
    doctor_id: int,
    number: str,
    at: datetime,
    *,
    branch: Branch | None = None,
    **extra,
) -> Visit:
    row = Visit(
        organisation_id=patient.organisation_id,
        branch_id=(branch.id if branch else patient.branch_id),
        patient_id=patient.id,
        visit_number=number,
        visited_at=at,
        doctor_id=doctor_id,
        **extra,
    )
    db.add(row)
    db.flush()
    return row


def _outside_branch(db: Session, world: SyntheticWorld) -> Branch:
    row = Branch(
        organisation_id=world.organisation.id,
        code=f"{world.organisation.code}X",
        name="Invented Camp Site",
        kind="outside_location",
    )
    db.add(row)
    db.flush()
    return row


_USER_SEEDS = iter(range(40, 99))


def _user(db: Session, world: SyntheticWorld, role_code: str, branch: Branch, name: str) -> AppUser:
    # A new seed for each user: the generator's mobiles are unique per seed.
    return Synthetic(db, seed=next(_USER_SEEDS)).user(
        world.organisation, name, PASSWORD, roles=[world.roles[role_code]], branches=[branch]
    )


def _search(client: TestClient, headers: dict[str, str], q: str = "", **body) -> dict:
    r = client.post(SEARCH, json={"q": q, **body}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _numbers(found: dict) -> list[str]:
    return [row["patient_number"] for row in found["items"]]


@pytest.fixture
def made(db, world):
    return Synthetic(db, seed=1).masters(world)


@pytest.fixture
def doctor(db, world, made) -> Doctor:
    return db.get(Doctor, made["doctors"][0]["id"])


@pytest.fixture
def gender(db, world, made) -> Gender:
    return db.get(Gender, made["genders"][0]["id"])


@pytest.fixture
def admin(client, world) -> dict[str, str]:
    return sign_in(client, world.users["admin"].username)


@pytest.fixture
def other_admin(client, other_world) -> dict[str, str]:
    return sign_in(client, other_world.users["admin"].username)


# --- Permissions and declarations (inv#3, §3.2) ---------------------------------------------------


def test_the_patient_permissions_are_declared_with_their_default_roles():
    assert MODULE_TITLES["patients"] == "Registration and patient profile"
    assert {c for c in PERMISSIONS if c.startswith("patients.")} == {
        "patients.view",
        "patients.manage",
        "patients.close_duplicate",
    }
    assert set(DEFAULT_ROLES["patients.view"]) == {
        "admin",
        "manager",
        "reception",
        "doctor",
        "procedure_staff",
        "pharmacist",
    }
    assert set(DEFAULT_ROLES["patients.manage"]) == {"admin", "reception"}
    assert set(DEFAULT_ROLES["patients.close_duplicate"]) == {"admin"}


def test_the_page_size_setting_and_the_activity_labels():
    from app.modules.audit.activity import TABLE_LABELS
    from app.modules.settings.catalogue import CATALOGUE

    page = CATALOGUE["patients.page_size"]
    assert (page.default, page.minimum, page.maximum, page.scope) == (20, 5, 100, "organisation")
    assert page.stage != "later"
    for table in ("patient", "visit", "patient_ledger", "patient_document"):
        assert table in TABLE_LABELS, table


def _patient_routes() -> list[tuple[str, str]]:
    found = []
    for ctx in iter_route_contexts(create_app().routes):
        route = ctx.original_route
        if isinstance(route, APIRoute) and (
            ctx.path.startswith(f"{API}/patients")
            or ctx.path.startswith(f"{API}/reception")
            or ctx.path.startswith(f"{API}/visits")
        ):
            found.extend((m, ctx.path) for m in route.methods)
    return found


def test_the_t1_routes_exist_and_search_text_never_travels_in_a_url():
    routes = set(_patient_routes())
    for expected in (
        ("POST", f"{API}/patients/search"),
        ("POST", f"{API}/patients/duplicates"),
        ("GET", f"{API}/reception/options"),
        ("GET", f"{API}/patients/{{patient_id}}"),
        ("GET", f"{API}/patients/{{patient_id}}/visits"),
        ("GET", f"{API}/patients/{{patient_id}}/documents/{{document_id}}/link"),
    ):
        assert expected in routes, expected
    # No route of the module takes a name, mobile or search text as a query parameter.
    for ctx in iter_route_contexts(create_app().routes):
        route = ctx.original_route
        if isinstance(route, APIRoute) and ctx.path.startswith((f"{API}/patients", f"{API}/reception")):
            names = {f.name for f in route.dependant.query_params}
            assert not names & {"q", "query", "name", "mobile", "full_name", "text"}, ctx.path


def test_search_by_get_with_the_text_in_the_url_is_not_offered(client, admin):
    r = client.get(f"{SEARCH}?q=anitha", headers=admin)
    # "search" is not a patient id: no route serves a search in the URL.
    assert r.status_code in (405, 422) and "items" not in r.text


def test_routes_without_the_permission_answer_403(client, db, world, made):
    a1 = world.branches[0]
    patient = _patient(db, a1, "ORGA900001", "Invented Person")
    no_rights = sign_in(client, world.users[f"desk_{a1.code}"].username)  # role without permissions
    calls = [
        ("POST", SEARCH, {"q": ""}),
        ("POST", DUPLICATES, {"mobile": "9000001001"}),
        ("GET", OPTIONS, None),
        ("GET", f"{API}/patients/{patient.id}", None),
        ("GET", f"{API}/patients/{patient.id}/visits", None),
        ("GET", f"{API}/patients/{patient.id}/documents/1/link", None),
    ]
    for method, url, body in calls:
        r = client.request(method, url, json=body, headers=no_rights)
        assert r.status_code == 403, (method, url, r.text)
        assert r.json()["error"]["code"] == "forbidden"


def test_a_doctor_views_but_does_not_run_the_duplicate_check(client, db, world, made):
    a1 = world.branches[0]
    doc_user = _user(db, world, "doctor", a1, "orga.doctor.view")
    reception = _user(db, world, "reception", a1, "orga.reception.desk")
    doc = sign_in(client, doc_user.username)
    desk = sign_in(client, reception.username)
    assert client.post(SEARCH, json={"q": ""}, headers=doc).status_code == 200
    assert client.post(DUPLICATES, json={"mobile": "9000001001"}, headers=doc).status_code == 403
    assert client.get(OPTIONS, headers=doc).status_code == 200
    assert client.post(DUPLICATES, json={"mobile": "9000001001"}, headers=desk).status_code == 200


# --- Search (PRD req. 1; AC3) --------------------------------------------------------------------


def test_search_by_name_words(client, db, world, admin, made, gender, doctor):
    a1 = world.branches[0]
    kumari = _patient(
        db, a1, "ORGA100011", "Anitha Kumari", "+919000010011", dob=date(1990, 5, 1), gender_id=gender.id
    )
    _patient(db, a1, "ORGA100012", "Anitha Nair", "+919000010012")
    _patient(db, a1, "ORGA100013", "Kumari Devi", "+919000010013")
    when = datetime(2026, 11, 2, 5, 30, tzinfo=UTC)
    _visit(db, kumari, doctor.id, "OPINV000001", when)

    found = _search(client, admin, "kumari anith")
    assert _numbers(found) == ["ORGA100011"]
    row = found["items"][0]
    assert row["full_name"] == "Anitha Kumari"
    assert row["mobile"] == "+919000010011"
    assert row["gender"] == gender.name
    assert isinstance(row["age"], int) and row["age"] >= 36
    assert row["last_visit"]["doctor"] == doctor.name
    assert row["last_visit"]["visited_at"].startswith("2026-11-02")
    assert set(_numbers(_search(client, admin, "ANITHA"))) == {"ORGA100011", "ORGA100012"}
    assert set(_numbers(_search(client, admin, "kumari"))) == {"ORGA100011", "ORGA100013"}


def test_search_wildcards_in_the_text_are_literal(client, db, world, admin):
    a1 = world.branches[0]
    _patient(db, a1, "ORGA100021", "Invented Percy", "+919000010021")
    _patient(db, a1, "ORGA100022", "Invented Under_score", "+919000010022")
    assert _numbers(_search(client, admin, "%")) == []
    assert _numbers(_search(client, admin, "under_")) == ["ORGA100022"]
    assert _numbers(_search(client, admin, "inven_ed")) == []  # "_" is not a wildcard


def test_search_by_mobile_digits(client, db, world, admin):
    a1 = world.branches[0]
    _patient(db, a1, "ORGA100031", "Invented Mobile One", "+919000031031")
    _patient(db, a1, "ORGA100032", "Invented Mobile Two", "+919000032032")
    assert _numbers(_search(client, admin, "31031")) == ["ORGA100031"]
    assert _numbers(_search(client, admin, "90000 31031")) == ["ORGA100031"]
    assert _numbers(_search(client, admin, "+91 90000-31031")) == ["ORGA100031"]
    assert _numbers(_search(client, admin, "09000031031")) == ["ORGA100031"]
    assert set(_numbers(_search(client, admin, "900003"))) == {"ORGA100031", "ORGA100032"}


def test_search_by_the_start_or_the_end_of_the_patient_number(client, db, world, admin):
    a1 = world.branches[0]
    _patient(db, a1, "ZQA0471", "Invented Number One", "+919000047101")
    _patient(db, a1, "ZQB0472", "Invented Number Two", "+919000047202")
    _patient(db, a1, "ORGA0473", "Invented Number Three", "+919000047303")
    assert _numbers(_search(client, admin, "zqa")) == ["ZQA0471"]  # start, any case
    assert set(_numbers(_search(client, admin, "ZQ"))) == {"ZQA0471", "ZQB0472"}
    assert _numbers(_search(client, admin, "0472")) == ["ZQB0472"]  # end (4+ digits)
    assert _numbers(_search(client, admin, "0471")) == ["ZQA0471"]
    assert _numbers(_search(client, admin, "QA0471")) == []  # the middle is not a start


def test_search_leaves_out_closed_inactive_and_outside_location_patients(client, db, world, admin):
    a1 = world.branches[0]
    kept = _patient(db, a1, "ORGA100041", "Invented Keepme Shown", "+919000041041")
    _patient(
        db, a1, "ORGA100042", "Invented Keepme Closed", "+919000041042",
        closed_into_id=kept.id, closed_at=datetime.now(UTC), closed_reason="Invented duplicate",
        closed_by=world.users["admin"].id,
    )  # fmt: skip
    _patient(db, a1, "ORGA100043", "Invented Keepme Inactive", "+919000041043", is_active=False)
    camp = _outside_branch(db, world)
    _patient(db, camp, "ORGA100044", "Invented Keepme Camp", "+919000041044")
    for q in ("keepme", "9000041", "ORGA10004", ""):
        numbers = _numbers(_search(client, admin, q))
        assert "ORGA100041" in numbers, q
        assert not {"ORGA100042", "ORGA100043", "ORGA100044"} & set(numbers), q


def test_the_filters_new_in_30_days_and_closed(client, db, world, admin):
    a1 = world.branches[0]
    now = datetime.now(UTC)
    kept = _patient(db, a1, "ORGA100051", "Invented Filter New", "+919000051051", registered_at=now)
    _patient(
        db, a1, "ORGA100052", "Invented Filter Old", "+919000051052", registered_at=now - timedelta(days=40)
    )
    _patient(
        db, a1, "ORGA100053", "Invented Filter Closed", "+919000051053",
        closed_into_id=kept.id, closed_at=now, closed_reason="Invented duplicate",
        closed_by=world.users["admin"].id,
    )  # fmt: skip
    assert set(_numbers(_search(client, admin, "filter"))) == {"ORGA100051", "ORGA100052"}
    assert _numbers(_search(client, admin, "filter", filter="new_30_days")) == ["ORGA100051"]
    closed = _search(client, admin, "filter", filter="closed")
    assert _numbers(closed) == ["ORGA100053"]
    assert closed["items"][0]["closed_into"]["patient_number"] == "ORGA100051"
    r = client.post(SEARCH, json={"q": "", "filter": "everything"}, headers=admin)
    assert r.status_code == 422


def test_search_order_exact_number_then_name_start_then_latest_visit(client, db, world, admin, doctor):
    a1 = world.branches[0]
    now = datetime.now(UTC)
    inside_old = _patient(db, a1, "ORGA100061", "Invented Anu Meera", "+919000061061")
    _visit(db, inside_old, doctor.id, "OPINV000061", now - timedelta(days=50))
    start_recent = _patient(db, a1, "ORGA100062", "Meera Invented", "+919000061062")
    _visit(db, start_recent, doctor.id, "OPINV000062", now - timedelta(days=1))
    _patient(db, a1, "ORGA100063", "Meera Novisit", "+919000061063")
    start_older = _patient(db, a1, "ORGA100064", "Meera Older", "+919000061064")
    _visit(db, start_older, doctor.id, "OPINV000064", now - timedelta(days=9))
    exact = _patient(db, a1, "MEERA", "Invented Exact Number", "+919000061065")
    _visit(db, exact, doctor.id, "OPINV000065", now - timedelta(days=400))
    assert _numbers(_search(client, admin, "meera")) == [
        "MEERA",  # the exact patient number
        "ORGA100062",  # name starts with the text, latest visit
        "ORGA100064",
        "ORGA100063",  # name starts with the text, no visit
        "ORGA100061",  # name contains the text
    ]


def test_search_pages_follow_the_page_size_setting(client, db, world, admin, set_setting):
    a1 = world.branches[0]
    for i in range(7):
        _patient(db, a1, f"ORGA1007{i:02d}", f"Invented Pager {i}", f"+9190000710{i:02d}")
    set_setting("patients.page_size", 5, organisation_id=world.organisation.id)
    first = _search(client, admin, "pager")
    assert (first["total"], first["page"], first["page_size"], len(first["items"])) == (7, 1, 5, 5)
    second = _search(client, admin, "pager", page=2)
    assert len(second["items"]) == 2
    assert not set(_numbers(first)) & set(_numbers(second))
    assert client.post(SEARCH, json={"q": "", "page": 0}, headers=admin).status_code == 422


def test_the_default_page_size_is_twenty(client, db, world, admin):
    a1 = world.branches[0]
    for i in range(22):
        _patient(db, a1, f"ORGA1008{i:02d}", f"Invented Twenty {i}", f"+9190000810{i:02d}")
    found = _search(client, admin, "twenty")
    assert (found["total"], found["page_size"], len(found["items"])) == (22, 20, 20)


# --- Duplicate check (PRD req. 2; BR-REG-006) -----------------------------------------------------


def _dups(client: TestClient, headers: dict[str, str], **body) -> list[dict]:
    r = client.post(DUPLICATES, json=body, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["items"]


def test_the_same_mobile_is_a_possible_duplicate(client, db, world, admin):
    a1 = world.branches[0]
    _patient(db, a1, "ORGA100091", "Invented Same Mobile", "+919000091091")
    found = _dups(client, admin, mobile="90000 91091", full_name="Somebody Else")
    assert [d["patient_number"] for d in found] == ["ORGA100091"]
    assert found[0]["reasons"] == ["same_mobile"]
    assert _dups(client, admin, mobile="9000091092") == []


def test_a_similar_name_with_the_same_date_of_birth_is_a_possible_duplicate(client, db, world, admin):
    a1 = world.branches[0]
    _patient(db, a1, "ORGA100101", "Anitha Kumari", "+919000101101", dob=date(1990, 5, 1))
    _patient(db, a1, "ORGA100102", "Lakshmi Invented", "+919000101102", dob=date(1985, 3, 3))
    _patient(db, a1, "ORGA100103", "Rekha Estimated", "+919000101103", dob=date(1970, 1, 1), estimated=True)

    found = _dups(client, admin, full_name="Anita K", date_of_birth="1990-05-01")
    assert [(d["patient_number"], d["reasons"]) for d in found] == [("ORGA100101", ["similar_name_same_dob"])]
    assert _dups(client, admin, full_name="Anita K", date_of_birth="1990-05-02") == []  # both exact
    assert _dups(client, admin, full_name="Laxmi", date_of_birth="1985-03-03") == []  # not similar
    # Either date estimated: the same birth year is enough.
    found = _dups(client, admin, full_name="Rekha", date_of_birth="1970-08-20")
    assert [d["patient_number"] for d in found] == ["ORGA100103"]
    age_now = date.today().year - 1990
    found = _dups(client, admin, full_name="Anitha", age=age_now)
    assert "ORGA100101" in [d["patient_number"] for d in found]


def test_both_reasons_are_named_once(client, db, world, admin):
    a1 = world.branches[0]
    _patient(db, a1, "ORGA100111", "Invented Bothways", "+919000111111", dob=date(1991, 1, 1))
    found = _dups(
        client, admin, mobile="9000111111", full_name="Mrs Invented Bothways", date_of_birth="1991-01-01"
    )
    assert len(found) == 1
    assert found[0]["reasons"] == ["same_mobile", "similar_name_same_dob"]


def test_closed_inactive_and_outside_location_patients_are_not_duplicates(client, db, world, admin):
    a1 = world.branches[0]
    kept = _patient(db, a1, "ORGA100121", "Invented Dupcheck Kept", "+919000121001")
    _patient(
        db, a1, "ORGA100122", "Invented Dupcheck Closed", "+919000121002",
        closed_into_id=kept.id, closed_at=datetime.now(UTC), closed_reason="Invented duplicate",
        closed_by=world.users["admin"].id,
    )  # fmt: skip
    _patient(db, a1, "ORGA100123", "Invented Dupcheck Off", "+919000121003", is_active=False)
    camp = _outside_branch(db, world)
    _patient(db, camp, "ORGA100124", "Invented Dupcheck Camp", "+919000121004")
    for mobile in ("9000121002", "9000121003", "9000121004"):
        assert _dups(client, admin, mobile=mobile) == [], mobile


def test_an_unusable_mobile_in_the_duplicate_check_is_ignored(client, db, world, admin):
    """The live check runs while the mobile is being typed: a part number finds nothing, no error."""
    a1 = world.branches[0]
    _patient(db, a1, "ORGA100131", "Invented Halfway", "+919000131131")
    assert _dups(client, admin, mobile="90001") == []
    r = client.post(DUPLICATES, json={"age": -3}, headers=admin)
    assert r.status_code == 422


# --- Details, visits, documents and options (PRD req. 3, 9; inv#12) ------------------------------


def _document(db: Session, patient: Patient, title: str = "Invented consent scan") -> PatientDocument:
    stored = StoredFile(
        organisation_id=patient.organisation_id,
        branch_id=patient.branch_id,
        category="document",
        storage_key=f"invented/{uuid.uuid4().hex}",
        content_type="application/pdf",
        size_bytes=10,
        sha256="0" * 64,
        linked_table="patient_document",
    )
    db.add(stored)
    db.flush()
    row = PatientDocument(
        organisation_id=patient.organisation_id,
        branch_id=patient.branch_id,
        patient_id=patient.id,
        stored_file_id=stored.id,
        title=title,
        document_date=date(2026, 1, 5),
    )
    db.add(row)
    db.flush()
    stored.linked_id = row.id
    db.flush()
    return row


def test_patient_details_with_opening_balance_closed_link_and_documents(client, db, world, admin, gender):
    a1 = world.branches[0]
    kept = _patient(
        db, a1, "ORGA100141", "Invented Details Kept", "+919000141141",
        dob=date(1988, 2, 2), gender_id=gender.id, email="kept@example.invalid", address="Invented Lane 1",
        notes="Invented note", referred_by="Invented Friend", title="Ms",
    )  # fmt: skip
    closed = _patient(
        db, a1, "ORGA100142", "Invented Details Closed", "+919000141142",
        closed_into_id=kept.id, closed_at=datetime.now(UTC), closed_reason="Invented duplicate",
        closed_by=world.users["admin"].id,
    )  # fmt: skip
    db.add(
        PatientLedger(
            organisation_id=kept.organisation_id, branch_id=kept.branch_id, patient_id=kept.id,
            entry_date=date(2026, 12, 1), entry_kind="opening_balance", amount=Decimal("1250.50"),
        )
    )  # fmt: skip
    db.flush()
    doc = _document(db, kept)

    r = client.get(f"{API}/patients/{kept.id}", headers=admin)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["patient_number"] == "ORGA100141" and body["full_name"] == "Invented Details Kept"
    assert body["title"] == "Ms" and body["gender"] == gender.name and body["gender_id"] == gender.id
    assert body["date_of_birth"] == "1988-02-02" and body["dob_is_estimated"] is False
    assert body["opening_balance"] == "1250.50"
    assert body["version"] == kept.version
    assert body["closed_into"] is None
    assert [c["patient_number"] for c in body["closed_records"]] == ["ORGA100142"]
    assert [d["id"] for d in body["documents"]] == [doc.id]
    assert body["documents"][0]["title"] == "Invented consent scan"

    # A closed record stays readable by id and links to the kept patient.
    r = client.get(f"{API}/patients/{closed.id}", headers=admin)
    assert r.status_code == 200, r.text
    assert r.json()["closed_into"]["patient_number"] == "ORGA100141"
    assert r.json()["opening_balance"] is None


def test_past_visits_newest_first_and_paged(client, db, world, admin, doctor, set_setting):
    a1 = world.branches[0]
    patient = _patient(db, a1, "ORGA100151", "Invented Visitor", "+919000151151")
    dept = Department(organisation_id=a1.organisation_id, branch_id=a1.id, code="INVD", name="Invented Dept")
    db.add(dept)
    db.flush()
    now = datetime.now(UTC)
    for i in range(6):
        _visit(
            db, patient, doctor.id, f"OPINV0001{i:02d}", now - timedelta(days=10 - i), department_id=dept.id
        )
    set_setting("patients.page_size", 5, organisation_id=world.organisation.id)
    r = client.get(f"{API}/patients/{patient.id}/visits", headers=admin)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total"] == 6 and len(body["items"]) == 5
    numbers = [v["visit_number"] for v in body["items"]]
    assert numbers == [f"OPINV0001{i:02d}" for i in (5, 4, 3, 2, 1)]
    first = body["items"][0]
    assert first["doctor"] == doctor.name and first["department"] == "Invented Dept"
    assert first["branch"] == a1.name
    r = client.get(f"{API}/patients/{patient.id}/visits?page=2", headers=admin)
    assert [v["visit_number"] for v in r.json()["items"]] == ["OPINV000100"]


def test_a_document_opens_through_a_signed_link(client, db, world, admin):
    a1 = world.branches[0]
    patient = _patient(db, a1, "ORGA100161", "Invented Docs", "+919000161161")
    other = _patient(db, a1, "ORGA100162", "Invented Other Docs", "+919000161162")
    doc = _document(db, patient)
    r = client.get(f"{API}/patients/{patient.id}/documents/{doc.id}/link", headers=admin)
    assert r.status_code == 200, r.text
    assert r.json()["url"].startswith(f"{API}/files/content/") and r.json()["expires_in"] > 0
    # The document of another patient is not reachable through this one.
    r = client.get(f"{API}/patients/{other.id}/documents/{doc.id}/link", headers=admin)
    assert r.status_code == 404


def test_registration_options(client, db, world, admin, made, doctor):
    a1, a2 = world.branches
    dept = Department(organisation_id=a1.organisation_id, branch_id=a1.id, code="INVO", name="Invented Opt")
    db.add(dept)
    db.flush()
    r = client.get(OPTIONS, headers={**admin, "X-Branch-Id": str(a1.id)})
    assert r.status_code == 200, r.text
    body = r.json()
    assert {g["name"] for g in body["genders"]} >= {"Invented Gender A", "Invented Gender B"}
    assert "Invented Flyer" in {s["name"] for s in body["enquiry_sources"]}
    assert "Invented Country" in {c["name"] for c in body["countries"]}
    assert "consultation" in {t.get("system_code") for t in body["appointment_types"]}
    assert "referral_agents" in body
    assert [d["name"] for d in body["doctors"]] == [doctor.name]
    assert "Invented Opt" in {d["name"] for d in body["departments"]}
    assert body["page_size"] == 20
    # The doctor works only at the first branch.
    r = client.get(OPTIONS, headers={**admin, "X-Branch-Id": str(a2.id)})
    assert r.status_code == 200 and r.json()["doctors"] == []


# --- Isolation (AC4; inv#2, REQ-LOC-007) ---------------------------------------------------------


def test_another_organisation_never_sees_the_patients(
    client, db, world, other_world, admin, other_admin, doctor
):
    a1 = world.branches[0]
    patient = _patient(db, a1, "ORGA100171", SECRET_NAME, SECRET_MOBILE, dob=date(1980, 1, 1))
    _visit(db, patient, doctor.id, "OPINV000171", datetime.now(UTC))
    doc = _document(db, patient)

    assert _search(client, other_admin, "zephyrine")["items"] == []
    assert _search(client, other_admin, "77123")["items"] == []
    assert _search(client, other_admin, "ORGA100171")["items"] == []
    assert _search(client, other_admin, "")["total"] == 0
    assert (
        _dups(client, other_admin, mobile=SECRET_MOBILE, full_name=SECRET_NAME, date_of_birth="1980-01-01")
        == []
    )
    for url in (
        f"{API}/patients/{patient.id}",
        f"{API}/patients/{patient.id}/visits",
        f"{API}/patients/{patient.id}/documents/{doc.id}/link",
    ):
        r = client.get(url, headers=other_admin)
        assert r.status_code == 404, (url, r.text)
        assert SECRET_NAME not in r.text
    # Its own organisation sees it.
    assert _numbers(_search(client, admin, "zephyrine")) == ["ORGA100171"]


def test_another_branch_never_sees_the_patients(client, db, world, doctor):
    a1, a2 = world.branches
    patient = _patient(db, a1, "ORGA100181", "Invented Branch One", "+919000181181", dob=date(1975, 6, 6))
    _visit(db, patient, doctor.id, "OPINV000181", datetime.now(UTC))
    doc = _document(db, patient)
    _patient(db, a2, "ORGA200181", "Invented Branch Two", "+919000181182")
    second = sign_in(client, _user(db, world, "reception", a2, "orga.reception.two").username)

    assert _numbers(_search(client, second, "invented branch")) == ["ORGA200181"]
    assert _numbers(_search(client, second, "181181")) == []
    assert _dups(client, second, mobile="9000181181") == []
    assert _dups(client, second, full_name="Invented Branch One", date_of_birth="1975-06-06") == []
    for url in (
        f"{API}/patients/{patient.id}",
        f"{API}/patients/{patient.id}/visits",
        f"{API}/patients/{patient.id}/documents/{doc.id}/link",
    ):
        assert client.get(url, headers=second).status_code == 404, url


def test_a_visit_at_another_branch_is_not_listed_to_a_user_of_the_patient_branch(client, db, world, doctor):
    """Visits are branch-owned: a user of the patient's branch sees only that branch's visits."""
    a1, a2 = world.branches
    patient = _patient(db, a1, "ORGA100191", "Invented Two Branch Visits", "+919000191191")
    _visit(db, patient, doctor.id, "OPINV000191", datetime.now(UTC))
    _visit(db, patient, doctor.id, "OPINV000192", datetime.now(UTC), branch=a2)
    first = sign_in(client, _user(db, world, "reception", a1, "orga.reception.one").username)
    r = client.get(f"{API}/patients/{patient.id}/visits", headers=first)
    assert r.status_code == 200
    assert [v["visit_number"] for v in r.json()["items"]] == ["OPINV000191"]


def test_an_outside_location_patient_is_not_readable_here(client, db, world, admin):
    camp = _outside_branch(db, world)
    patient = _patient(db, camp, "ORGA100201", "Invented Camp Patient", "+919000201201")
    assert client.get(f"{API}/patients/{patient.id}", headers=admin).status_code == 404
    assert client.get(f"{API}/patients/{patient.id}/visits", headers=admin).status_code == 404


def test_no_name_or_mobile_reaches_the_log(client, db, world, admin, caplog, monkeypatch):
    # Alembic's logging set-up at the start of the test run disables loggers that exist already.
    monkeypatch.setattr(logging.getLogger("app.request"), "disabled", False)
    a1 = world.branches[0]
    patient = _patient(db, a1, "ORGA100211", SECRET_NAME, SECRET_MOBILE, dob=date(1980, 1, 1))
    caplog.set_level(logging.DEBUG)
    _search(client, admin, SECRET_NAME)
    _search(client, admin, SECRET_MOBILE)
    _dups(client, admin, mobile=SECRET_MOBILE, full_name=SECRET_NAME, date_of_birth="1980-01-01")
    assert client.get(f"{API}/patients/{patient.id}", headers=admin).status_code == 200
    assert caplog.records, "the request log wrote nothing"
    text = caplog.text + " ".join(str(r.args) for r in caplog.records)
    for secret in (SECRET_NAME, "Zephyrine", "Quillfeather", SECRET_MOBILE, "9000077123", "77123"):
        assert secret not in text, secret


# --- Control characters in the typed text (review #45 F1; AC4) -----------------------------------


@pytest.mark.parametrize(
    ("url", "body", "field"),
    [
        (SEARCH, {"q": "Zephyrine\u0000Quill"}, "q"),
        (SEARCH, {"q": "Zephyrine\u0007Quill"}, "q"),
        (SEARCH, {"q": "Zephyrine\nQuill"}, "q"),
        (DUPLICATES, {"full_name": "Zephyrine\u0000Quill", "date_of_birth": "1980-01-01"}, "full_name"),
        (DUPLICATES, {"mobile": "90000\u000077123"}, "mobile"),
    ],
)
def test_control_characters_are_refused_before_any_query_and_never_logged(
    app, world, caplog, monkeypatch, url, body, field
):
    for name in ("app.request", "app.errors"):
        monkeypatch.setattr(logging.getLogger(name), "disabled", False)
    caplog.set_level(logging.DEBUG)
    with TestClient(app, base_url="http://testserver", raise_server_exceptions=False) as client:
        headers = sign_in(client, world.users["admin"].username)
        r = client.post(url, json=body, headers=headers)
    assert r.status_code == 422, r.text
    error = r.json()["error"]
    assert error["code"] == "validation_error" and error["field"] == field
    assert "Zephyrine" not in r.text and "77123" not in r.text
    text = caplog.text + " ".join(str(rec.args) for rec in caplog.records)
    for secret in ("Zephyrine", "Quill", "77123"):
        assert secret not in text, secret
