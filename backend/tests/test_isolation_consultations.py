"""Isolation of the consultations module (F-09-T5; task #83; PRD #78 req. 13; tech spec #78 §Security
implications, §Contracts routes, §Testing T5; inv#2, inv#3).

AC4: every route of the module, read from the route table (the consultations routes and the notes routes),
has an organisation case and a branch case. Another organisation's consultation, patient, visit or journey,
and one at a branch the user does not hold, answer 404 on every route that names one; the routes that name
nothing show nothing of the other organisation or branch. A route added to the module without a case here
fails the coverage test. Every name, number and text is invented (inv#8).
"""

from typing import Any

import pytest
from fastapi.routing import APIRoute, iter_route_contexts

from app.core.permissions import PERMISSIONS
from app.main import create_app
from app.modules.masters.models.clinical import DiagnosisKeyword
from app.modules.masters.models.pharmacy import Medicine
from tests.appointments_support import error, ok, patient
from tests.conftest import sign_in
from tests.consultations_support import API, BRANCH_HEADER, CONSULTATIONS, Scene, build, key
from tests.test_consultation_content import _save
from tests.test_consultation_lifecycle import _submit

MODULES = ("app.modules.consultations.routes", "app.modules.consultations.notes")


def _module_routes() -> set[tuple[str, str]]:
    found = set()
    for ctx in iter_route_contexts(create_app().routes):
        route = ctx.original_route
        if isinstance(route, APIRoute) and route.endpoint.__module__ in MODULES:
            found.update((m, ctx.path.removeprefix(API)) for m in route.methods)
    return found


ROUTES = _module_routes()
NAMING = {(m, p) for m, p in ROUTES if "{consultation_id}" in p}
PATIENT = {("GET", "/patients/{patient_id}/consultations")}
JOURNEY = {("GET", "/journeys/{journey_id}/consultations")}
START = {("POST", "/consultations")}
NO_ID = {
    ("GET", "/consultations/options"),
    ("GET", "/consultations/queue"),
    ("POST", "/consultations/medicines/search"),
    ("POST", "/consultations/diagnosis-keywords"),
}


def test_the_route_table_is_covered_by_the_cases_of_this_file():
    covered = NAMING | PATIENT | JOURNEY | START | NO_ID
    assert len(ROUTES) >= 19, sorted(ROUTES)
    assert ROUTES == covered, sorted(ROUTES ^ covered)
    assert {("GET", "/consultations/{consultation_id}/versions/{number}"),
            ("GET", "/consultations/{consultation_id}/print"),
            ("GET", "/consultations/{consultation_id}/notes/{field}/versions")} <= NAMING  # fmt: skip


@pytest.fixture
def c(client, db, world) -> Scene:
    return build(client, db, world)


def _naming_calls(cid: int, journey_id: int) -> list[tuple[str, str, Any]]:
    """(method, url, body) of every route that names consultation ``cid``."""
    bodies: dict[tuple[str, str], Any] = {
        ("PUT", "/consultations/{consultation_id}"): {"version": 1},
        ("POST", "/consultations/{consultation_id}/journeys"): {"journey_id": journey_id, "version": 1},
        ("POST", "/consultations/{consultation_id}/journeys/start"): {"version": 1},
        ("POST", "/consultations/{consultation_id}/journeys/{journey_id}/unlink"): {"version": 1},
        ("POST", "/consultations/{consultation_id}/submit"): {"version": 1},
        ("POST", "/consultations/{consultation_id}/reopen"): {"version": 1, "reason": "Invented reason"},
        ("POST", "/consultations/{consultation_id}/notes/{field}"): {"text": "Invented", "based_on": 0},
        ("POST", "/consultations/{consultation_id}/notes/{field}/review"): {"number": 1},
    }
    calls = []
    for method, path in sorted(NAMING):
        url = (
            path.replace("{consultation_id}", str(cid))
            .replace("{journey_id}", str(journey_id))
            .replace("{field}", "findings")
            .replace("{number}", "1")
        )
        calls.append((method, API + url, bodies.get((method, path))))
    assert len(calls) == len(NAMING)
    return calls


def _refused_as_not_found(c: Scene, headers: dict[str, str], calls: list[tuple[str, str, Any]]) -> None:
    for method, url, body in calls:
        r = c.client.request(method, url, json=body, headers={**headers, **key()})
        assert r.status_code == 404, (method, url, r.status_code, r.text)
        assert r.json()["error"]["code"] == "not_found", (method, url, r.text)


def _a2_consultation(c: Scene) -> tuple[int, Any, Any, Any]:
    """A submitted consultation at branch A2 of a patient registered at A2, with its journey and visit."""
    a2 = {**c.users["doctor"], BRANCH_HEADER: str(c.a2.id)}
    who = patient(c.db, c.a2, "ZCN0802", "Invented Branch Tallow", "+919000081802")
    journey = c.journey(who, branch=c.a2)
    visit = c.visit(who, branch=c.a2)
    cid = c.started(visit, a2)["id"]
    ok(c.link(cid, journey.id, a2), 201)
    ok(_save(c, cid, {"follow_up": {"kind": "not_required"}}, a2))
    ok(_submit(c, cid, a2), 201)
    return cid, who, journey, visit


def _every_code_user(c: Scene, branches: list[Any]) -> dict[str, str]:
    """A user holding every consultation, journey and patient code at ``branches`` only."""
    codes = [code for code in PERMISSIONS if code.split(".")[0] in ("consultations", "journeys", "patients")]
    return c.user(permissions=codes, branches=branches)


# --- The organisation case ----------------------------------------------------------------------------


def test_another_organisations_records_answer_not_found_on_every_route_that_names_one(c, other_world):
    cid, who, journey, visit = _a2_consultation(c)
    stranger = sign_in(c.client, other_world.users["admin"].username)
    _refused_as_not_found(c, stranger, _naming_calls(cid, journey.id))
    error(c.client.get(f"{API}/patients/{who.id}/consultations", headers=stranger), 404, "not_found")
    error(c.client.get(f"{API}/journeys/{journey.id}/consultations", headers=stranger), 404, "not_found")
    # A start naming our visit is not found; the routes that name nothing show nothing of ours.
    error(c.client.post(CONSULTATIONS, json={"visit_id": visit.id}, headers={**stranger, **key()}), 404,
          "not_found")  # fmt: skip
    assert ok(c.client.get(f"{CONSULTATIONS}/queue", headers=stranger))["items"] == []
    c.db.add(DiagnosisKeyword(organisation_id=c.org, name="Invented Ours Only"))
    c.db.flush()
    options = ok(c.client.get(f"{CONSULTATIONS}/options", headers=stranger))
    assert "Invented Ours Only" not in {k["name"] for k in options["diagnosis_keywords"]}
    theirs = ok(c.client.post(f"{CONSULTATIONS}/diagnosis-keywords", json={"name": "Invented Theirs Only"},
                              headers={**stranger, **key()}), 201)  # fmt: skip
    ours = ok(c.client.get(f"{CONSULTATIONS}/options", headers=c.users["doctor"]))
    assert theirs["keyword"]["id"] not in {k["id"] for k in ours["diagnosis_keywords"]}
    c.db.add(Medicine(organisation_id=c.org, item_code="INV-ISO1", name="Invented Isolation Gel"))
    c.db.flush()
    search = {"q": "Isolation Gel"}
    assert (
        ok(c.client.post(f"{CONSULTATIONS}/medicines/search", json=search, headers=stranger))["medicines"]
        == []
    )
    assert (
        len(ok(c.client.post(f"{CONSULTATIONS}/medicines/search", json=search, headers=c.admin))["medicines"])
        == 1
    )
    # Ours still answers.
    assert ok(c.client.get(f"{CONSULTATIONS}/{cid}", headers=c.admin))["consultation"]["id"] == cid


# --- The branch case ----------------------------------------------------------------------------------


def test_a_consultation_at_a_branch_the_user_does_not_hold_answers_not_found_on_every_route(c):
    cid, who, journey, visit = _a2_consultation(c)
    a1_only = _every_code_user(c, [c.a1])
    _refused_as_not_found(c, a1_only, _naming_calls(cid, journey.id))
    error(c.client.get(f"{API}/patients/{who.id}/consultations", headers=a1_only), 404, "not_found")
    error(c.client.get(f"{API}/journeys/{journey.id}/consultations", headers=a1_only), 404, "not_found")
    error(c.client.post(CONSULTATIONS, json={"visit_id": visit.id}, headers={**a1_only, **key()}), 404,
          "not_found")  # fmt: skip
    # The routes that name nothing answer for the branch held only.
    assert ok(c.client.get(f"{CONSULTATIONS}/queue", headers=a1_only))["branch_id"] == c.a1.id
    on_a2 = {**a1_only, BRANCH_HEADER: str(c.a2.id)}
    error(c.client.get(f"{CONSULTATIONS}/queue", headers=on_a2), 403, "branch_forbidden")
    # A user holding A2 reads it; the same user with A1 only does not see it among the patient's.
    a2_user = _every_code_user(c, [c.a2])
    assert ok(c.client.get(f"{CONSULTATIONS}/{cid}", headers=a2_user))["consultation"]["id"] == cid
    listed = ok(c.client.get(f"{API}/patients/{who.id}/consultations", headers=a2_user))
    assert [i["id"] for i in listed["items"]] == [cid]


def test_a_reader_holding_a1_does_not_see_the_patients_a2_consultation_in_the_list(c):
    a2 = {**c.users["doctor"], BRANCH_HEADER: str(c.a2.id)}
    journey = c.journey(c.p1, branch=c.a2)
    cid = c.started(c.visit(c.p1, branch=c.a2), a2)["id"]
    ok(c.link(cid, journey.id, a2), 201)
    ok(_save(c, cid, {"follow_up": {"kind": "not_required"}}, a2))
    ok(_submit(c, cid, a2), 201)
    a1_only = _every_code_user(c, [c.a1])
    assert ok(c.client.get(f"{API}/patients/{c.p1.id}/consultations", headers=a1_only))["items"] == []
    error(c.client.get(f"{CONSULTATIONS}/{cid}", headers=a1_only), 404, "not_found")
