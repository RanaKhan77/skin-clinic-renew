"""Isolation of the patients module, route by route (F-06-T3; task #47 AC3; Master PRD F-06-T06; PRD #44
req. 12; REQ-LOC-007; tech spec #44 §Contracts routes "every one has an organisation and a branch
isolation case", §Security; inv#2, inv#3).

The routes are read from the application's route table: every route of the patients module's router,
as mounted in the application, must have a case in ``CASES`` below, so a new route without one fails
``test_every_patients_route_has_an_isolation_case``. Each case runs twice: as the administrator of
another organisation, and as an administrator of this organisation limited to the other branch.
Both hold every permission, so only scoping keeps them out: another organisation's or branch's
patient, visit, document and slip answer 404 (never 403), and nothing of them appears in a list. A
third test runs every route without the permission (403).

Every name, number and mobile is invented (inv#8).
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.devdata.synthetic import Synthetic, SyntheticWorld
from app.main import create_app
from app.modules.files.models import StoredFile
from app.modules.masters.models.doctors import Doctor, DoctorBranch
from app.modules.masters.models.lists import Gender
from app.modules.org.models import Branch
from app.modules.patients.models import Patient, PatientDocument, Visit
from tests.conftest import PASSWORD, sign_in

API = "/api/v1"

# Values stored only on this organisation's first branch; none may reach an intruder's response.
SECRET_NAME = "Quorvalda Penhallow"
SECRET_MOBILE = "+919000088801"
SECRET_DOB = "1979-09-09"


def _key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


def _patient(db: Session, branch: Branch, number: str, name: str, mobile: str, **extra) -> Patient:
    row = Patient(
        organisation_id=branch.organisation_id,
        branch_id=branch.id,
        patient_number=number,
        full_name=name,
        mobile=mobile,
        **extra,
    )
    db.add(row)
    db.flush()
    return row


def _document(db: Session, patient: Patient) -> PatientDocument:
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
        title="Invented scan",
    )
    db.add(row)
    db.flush()
    stored.linked_id = row.id
    db.flush()
    return row


def _visit(db: Session, patient: Patient, doctor_id: int, number: str) -> Visit:
    row = Visit(
        organisation_id=patient.organisation_id,
        branch_id=patient.branch_id,
        patient_id=patient.id,
        visit_number=number,
        visited_at=datetime.now(UTC),
        doctor_id=doctor_id,
    )
    db.add(row)
    db.flush()
    return row


# --- The scene -----------------------------------------------------------------------------------


@dataclass
class Scene:
    """This organisation's records on its first branch, and the intruder's own records."""

    client: TestClient
    db: Session
    headers: dict[str, str]
    patient: Patient  # open, with a visit and a document
    kept: Patient
    closed: Patient  # closed into ``kept``
    visit: Visit
    document: PatientDocument
    doctor: Doctor  # works at the first branch only
    gender: Gender
    own_patient: Patient  # the intruder's own patient, at the intruder's branch
    own_doctor: Doctor  # works at the intruder's branch
    own_gender_id: int

    def ours_untouched(self) -> None:
        for row in (self.patient, self.kept, self.closed):
            self.db.refresh(row)
        assert self.patient.version == 1 and self.patient.full_name == SECRET_NAME
        assert self.patient.closed_into_id is None
        assert self.closed.closed_into_id == self.kept.id and self.closed.version == 1
        visits = self.db.scalar(
            select(func.count()).select_from(Visit).where(Visit.patient_id == self.patient.id)
        )
        assert visits == 1


def _clean(r) -> None:
    assert SECRET_NAME not in r.text and SECRET_MOBILE not in r.text and "ZQI0001" not in r.text


def _gone(r) -> None:
    assert r.status_code == 404, r.text
    _clean(r)


def _setup(db: Session, world: SyntheticWorld, made: dict) -> dict[str, Any]:
    a1 = world.branches[0]
    doctor = db.get(Doctor, made["doctors"][0]["id"])
    doctor.consultation_fee = Decimal("300.00")
    db.flush()
    patient = _patient(
        db, a1, "ZQI0001", SECRET_NAME, SECRET_MOBILE, date_of_birth=date.fromisoformat(SECRET_DOB)
    )
    kept = _patient(db, a1, "ZQI0002", "Invented Isolation Kept", "+919000088802")
    closed = _patient(
        db, a1, "ZQI0003", "Invented Isolation Closed", "+919000088803",
        closed_into_id=kept.id, closed_at=datetime.now(UTC), closed_by=world.users["admin"].id,
        closed_reason="Invented duplicate",
    )  # fmt: skip
    return {
        "patient": patient,
        "kept": kept,
        "closed": closed,
        "visit": _visit(db, patient, doctor.id, "ZQI-V1"),
        "document": _document(db, patient),
        "doctor": doctor,
        "gender": db.get(Gender, made["genders"][0]["id"]),
    }


def _own_doctor(db: Session, organisation_id: int, branch: Branch) -> Doctor:
    row = Doctor(
        organisation_id=organisation_id, name="Dr Invented Intruder Side", consultation_fee=Decimal("100")
    )
    db.add(row)
    db.flush()
    db.add(DoctorBranch(organisation_id=organisation_id, branch_id=branch.id, doctor_id=row.id))
    db.flush()
    return row


def _org_scene(client, db, world, other_world, made) -> Scene:
    ours = _setup(db, world, made)
    theirs = Synthetic(db, seed=2).masters(other_world)
    b1 = other_world.branches[0]
    own = _patient(db, b1, "ZQO0001", "Invented Other Org Person", "+919000088901")
    return Scene(
        client=client, db=db, headers=sign_in(client, other_world.users["admin"].username),
        own_patient=own, own_doctor=_own_doctor(db, other_world.organisation.id, b1),
        own_gender_id=theirs["genders"][0]["id"], **ours,
    )  # fmt: skip


def _branch_scene(client, db, world, made) -> Scene:
    ours = _setup(db, world, made)
    a2 = world.branches[1]
    intruder = Synthetic(db, seed=477).user(
        world.organisation, "orga.admin.second", PASSWORD, roles=[world.roles["admin"]], branches=[a2]
    )
    own = _patient(db, a2, "ZQB0001", "Invented Second Branch Person", "+919000088951")
    return Scene(
        client=client, db=db, headers=sign_in(client, intruder.username),
        own_patient=own, own_doctor=_own_doctor(db, world.organisation.id, a2),
        own_gender_id=ours["gender"].id, **ours,
    )  # fmt: skip


# --- One case per route --------------------------------------------------------------------------


def _options(s: Scene) -> None:
    r = s.client.get(f"{API}/reception/options", headers=s.headers)
    assert r.status_code == 200, r.text
    assert s.doctor.id not in {d["id"] for d in r.json()["doctors"]}
    assert s.own_doctor.id in {d["id"] for d in r.json()["doctors"]}


def _search(s: Scene) -> None:
    ours = {s.patient.id, s.kept.id, s.closed.id}
    for body in (
        {"q": "quorvalda"}, {"q": "88801"}, {"q": "ZQI0001"}, {"q": ""},
        {"q": "", "filter": "closed"}, {"q": "", "filter": "new_30_days"},
    ):  # fmt: skip
        r = s.client.post(f"{API}/patients/search", json=body, headers=s.headers)
        assert r.status_code == 200, r.text
        found = {i["id"] for i in r.json()["items"]}
        assert not found & ours, body
        _clean(r)
    r = s.client.post(f"{API}/patients/search", json={"q": ""}, headers=s.headers)
    assert s.own_patient.id in {i["id"] for i in r.json()["items"]}


def _duplicates(s: Scene) -> None:
    body = {"mobile": SECRET_MOBILE, "full_name": SECRET_NAME, "date_of_birth": SECRET_DOB}
    r = s.client.post(f"{API}/patients/duplicates", json=body, headers=s.headers)
    assert r.status_code == 200 and r.json()["items"] == [], r.text


def _register(s: Scene) -> None:
    # Our doctor cannot be used from the other side, and nothing is written to our branch.
    body = {
        "full_name": "Invented New Elsewhere", "mobile": SECRET_MOBILE, "gender_id": s.own_gender_id,
        "date_of_birth": SECRET_DOB, "visit": {"doctor_id": s.doctor.id},
    }  # fmt: skip
    r = s.client.post(f"{API}/patients", json=body, headers={**s.headers, **_key()})
    assert r.status_code == 422 and r.json()["error"]["code"] == "doctor_not_at_branch", r.text
    # A save on their own side never lists our patient as a possible duplicate, and lands there.
    body["visit"] = {"doctor_id": s.own_doctor.id}
    r = s.client.post(f"{API}/patients", json=body, headers={**s.headers, **_key()})
    assert r.status_code == 201, r.text
    assert SECRET_NAME not in r.text and "ZQI0001" not in r.text
    assert r.json()["patient"]["branch_id"] == s.own_patient.branch_id


def _details(s: Scene) -> None:
    for row in (s.patient, s.closed):
        _gone(s.client.get(f"{API}/patients/{row.id}", headers=s.headers))


def _edit(s: Scene) -> None:
    for row in (s.patient, s.closed):
        _gone(
            s.client.patch(
                f"{API}/patients/{row.id}", json={"version": 1, "full_name": "Invented X"}, headers=s.headers
            )
        )


def _visits(s: Scene) -> None:
    _gone(s.client.get(f"{API}/patients/{s.patient.id}/visits", headers=s.headers))


def _open_visit(s: Scene) -> None:
    r = s.client.post(
        f"{API}/patients/{s.patient.id}/visits",
        json={"doctor_id": s.own_doctor.id},
        headers={**s.headers, **_key()},
    )
    _gone(r)


def _document_link(s: Scene) -> None:
    _gone(s.client.get(f"{API}/patients/{s.patient.id}/documents/{s.document.id}/link", headers=s.headers))
    # Our document through their own patient: 404 as well.
    _gone(
        s.client.get(f"{API}/patients/{s.own_patient.id}/documents/{s.document.id}/link", headers=s.headers)
    )


def _charges(s: Scene) -> None:
    r = s.client.post(
        f"{API}/visits/charges",
        json={"doctor_id": s.own_doctor.id, "patient_id": s.patient.id},
        headers=s.headers,
    )
    _gone(r)
    r = s.client.post(f"{API}/visits/charges", json={"doctor_id": s.doctor.id}, headers=s.headers)
    assert r.status_code == 422 and r.json()["error"]["code"] == "doctor_not_at_branch", r.text


def _slip(s: Scene) -> None:
    _gone(s.client.get(f"{API}/visits/{s.visit.id}/slip", headers=s.headers))


def _close(s: Scene) -> None:
    body = {"kept_patient_id": s.own_patient.id, "reason": "Invented", "version": 1}
    _gone(s.client.post(f"{API}/patients/{s.patient.id}/close", json=body, headers=s.headers))
    # Their own patient cannot be closed into ours: it is not found from their side.
    body = {"kept_patient_id": s.patient.id, "reason": "Invented", "version": 1}
    r = s.client.post(f"{API}/patients/{s.own_patient.id}/close", json=body, headers=s.headers)
    assert r.status_code == 409 and r.json()["error"]["code"] == "kept_patient_not_found", r.text
    _clean(r)
    s.db.refresh(s.own_patient)
    assert s.own_patient.closed_into_id is None


def _reopen(s: Scene) -> None:
    _gone(s.client.post(f"{API}/patients/{s.closed.id}/reopen", json={"version": 1}, headers=s.headers))


CASES: dict[tuple[str, str], Callable[[Scene], None]] = {
    ("GET", f"{API}/reception/options"): _options,
    ("POST", f"{API}/patients/search"): _search,
    ("POST", f"{API}/patients/duplicates"): _duplicates,
    ("POST", f"{API}/patients"): _register,
    ("GET", f"{API}/patients/{{patient_id}}"): _details,
    ("PATCH", f"{API}/patients/{{patient_id}}"): _edit,
    ("GET", f"{API}/patients/{{patient_id}}/visits"): _visits,
    ("POST", f"{API}/patients/{{patient_id}}/visits"): _open_visit,
    ("GET", f"{API}/patients/{{patient_id}}/documents/{{document_id}}/link"): _document_link,
    ("POST", f"{API}/visits/charges"): _charges,
    ("GET", f"{API}/visits/{{visit_id}}/slip"): _slip,
    ("POST", f"{API}/patients/{{patient_id}}/close"): _close,
    ("POST", f"{API}/patients/{{patient_id}}/reopen"): _reopen,
}


def _module_routes() -> set[tuple[str, str]]:
    """(method, full path) of every route of the patients module's own router, read from the
    application's route table, whatever its path (Verify R5)."""
    from app.modules.patients.routes import router

    own = {route.endpoint for route in router.routes if isinstance(route, APIRoute)}
    found: set[tuple[str, str]] = set()
    mounted = set()
    for ctx in iter_route_contexts(create_app().routes):
        route = ctx.original_route
        if isinstance(route, APIRoute) and route.endpoint in own:
            mounted.add(route.endpoint)
            found.update((method, ctx.path) for method in route.methods)
    assert mounted == own, "a route of the patients router is not mounted in the application"
    return found


def test_every_patients_route_has_an_isolation_case():
    routes = _module_routes()
    assert len(routes) >= 13, "route discovery found too few patients routes"
    assert routes == set(CASES), {"without a case": routes - set(CASES), "stale cases": set(CASES) - routes}


def test_route_discovery_follows_the_patients_router_not_a_path_prefix(monkeypatch):
    """A route of the module outside /patients, /visits and /reception still needs a case (Verify R5;
    review #47 F2)."""
    from app.modules.patients.routes import router

    monkeypatch.setattr(router, "routes", list(router.routes))

    def probe() -> dict[str, str]:
        return {}

    router.add_api_route("/elsewhere/probe", probe, methods=["GET"])
    assert ("GET", f"{API}/elsewhere/probe") in _module_routes()


@pytest.fixture
def made(db, world):
    return Synthetic(db, seed=1).masters(world)


@pytest.mark.parametrize("route", sorted(CASES), ids=lambda r: f"{r[0]} {r[1]}")
def test_another_organisation_cannot_reach_this_organisation_through(
    route, client, db, world, other_world, made
):
    scene = _org_scene(client, db, world, other_world, made)
    CASES[route](scene)
    scene.ours_untouched()


@pytest.mark.parametrize("route", sorted(CASES), ids=lambda r: f"{r[0]} {r[1]}")
def test_another_branch_cannot_reach_this_branch_through(route, client, db, world, made):
    scene = _branch_scene(client, db, world, made)
    CASES[route](scene)
    scene.ours_untouched()


# --- Without the permission: 403 ------------------------------------------------------------------


def _url(path: str, s: dict[str, Any]) -> str:
    patient = s["closed"] if path.endswith("/reopen") else s["patient"]
    return (
        path.replace("{patient_id}", str(patient.id))
        .replace("{document_id}", str(s["document"].id))
        .replace("{visit_id}", str(s["visit"].id))
    )


_BODIES: dict[tuple[str, str], Callable[[dict[str, Any]], Any]] = {
    ("POST", f"{API}/patients/search"): lambda s: {"q": ""},
    ("POST", f"{API}/patients/duplicates"): lambda s: {"mobile": SECRET_MOBILE},
    ("POST", f"{API}/patients"): lambda s: {
        "full_name": "Invented",
        "mobile": "9000088999",
        "gender_id": s["gender"].id,
        "date_of_birth": SECRET_DOB,
        "visit": {"doctor_id": s["doctor"].id},
    },  # fmt: skip
    ("PATCH", f"{API}/patients/{{patient_id}}"): lambda s: {"version": 1, "full_name": "Invented X"},
    ("POST", f"{API}/patients/{{patient_id}}/visits"): lambda s: {"doctor_id": s["doctor"].id},
    ("POST", f"{API}/visits/charges"): lambda s: {"doctor_id": s["doctor"].id},
    ("POST", f"{API}/patients/{{patient_id}}/close"): lambda s: {
        "kept_patient_id": s["kept"].id,
        "reason": "Invented",
        "version": 1,
    },  # fmt: skip
    ("POST", f"{API}/patients/{{patient_id}}/reopen"): lambda s: {"version": 1},
}


@pytest.mark.parametrize("route", sorted(CASES), ids=lambda r: f"{r[0]} {r[1]}")
def test_a_user_without_the_permission_gets_403_from(route, client, db, world, made):
    s = _setup(db, world, made)
    desk = sign_in(client, world.users[f"desk_{world.branches[0].code}"].username)  # no permissions
    method, path = route
    body = _BODIES.get(route, lambda _s: None)(s)
    r = client.request(method, _url(path, s), json=body, headers={**desk, **_key()})
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden", r.text
    _clean(r)


# --- Outside locations (REQ-LOC-007) --------------------------------------------------------------


def test_an_outside_location_patient_never_appears_in_search_or_duplicates_and_is_never_closed(
    client, db, world, made
):
    camp = Branch(
        organisation_id=world.organisation.id, code=f"{world.organisation.code}X",
        name="Invented Camp Site", kind="outside_location",
    )  # fmt: skip
    db.add(camp)
    db.flush()
    outside = _patient(
        db, camp, "ZQL0001", "Invented Outside Person", "+919000088701", date_of_birth=date(1985, 1, 1)
    )
    ours = _patient(db, world.branches[0], "ZQL0002", "Invented Clinic Person", "+919000088702")
    admin = sign_in(client, world.users["admin"].username)  # every branch, every permission
    for body in (
        {"q": "outside"}, {"q": "88701"}, {"q": "ZQL0001"}, {"q": ""},
        {"q": "", "filter": "closed"}, {"q": "", "filter": "new_30_days"},
    ):  # fmt: skip
        r = client.post(f"{API}/patients/search", json=body, headers=admin)
        assert outside.id not in {i["id"] for i in r.json()["items"]}, body
    for body in (
        {"mobile": "9000088701"},
        {"full_name": "Invented Outside Person", "date_of_birth": "1985-01-01"},
        {"full_name": "Invented Outside Person", "age": 40},
    ):
        r = client.post(f"{API}/patients/duplicates", json=body, headers=admin)
        assert r.status_code == 200 and r.json()["items"] == [], (body, r.text)
    # Never merged: neither closed nor kept.
    close = {"kept_patient_id": ours.id, "reason": "Invented", "version": 1}
    assert client.post(f"{API}/patients/{outside.id}/close", json=close, headers=admin).status_code == 404
    close = {"kept_patient_id": outside.id, "reason": "Invented", "version": 1}
    r = client.post(f"{API}/patients/{ours.id}/close", json=close, headers=admin)
    assert r.status_code == 409 and r.json()["error"]["code"] == "kept_patient_not_found", r.text
    db.refresh(outside)
    db.refresh(ours)
    assert outside.closed_into_id is None and ours.closed_into_id is None
