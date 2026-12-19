"""Isolation of the journeys module (F-10-T4; task #66; PRD #62 req. 16, 23; tech spec #62 §Security
implications, §Testing T4; inv#2, inv#3, inv#21).

AC3: every route of the module, read from the route table, has an organisation case, a branch case and an
own-journey case. Another organisation's journey, a journey at a branch the user does not hold, and another
doctor's journey for a user without ``journeys.view_all`` answer 404 on every route that names one; the
routes that list answer without it. A route added to the module without a case here fails the coverage
test. Every name, number and mobile is invented (inv#8).
"""

from typing import Any

import pytest
from fastapi.routing import APIRoute, iter_route_contexts

from app.main import create_app
from tests.appointments_support import error, ok, patient
from tests.conftest import PASSWORD, sign_in
from tests.test_journeys import (
    API,
    BRANCH_HEADER,
    J,
    World,
    _write_calls,
    key,
)
from tests.test_journeys import w as journeys_world  # noqa: F401


def _module_routes() -> set[tuple[str, str]]:
    """(method, path under /api/v1) of every route whose handler lives in the journeys module."""
    found = set()
    for ctx in iter_route_contexts(create_app().routes):
        route = ctx.original_route
        if isinstance(route, APIRoute) and route.endpoint.__module__ == "app.modules.journeys.routes":
            found.update((m, ctx.path.removeprefix(API)) for m in route.methods)
    return found


ROUTES = _module_routes()
# The routes that name a journey: 404 for a journey the user may not see.
NAMING = {(m, p) for m, p in ROUTES if "{journey_id}" in p}
# The routes that list or name a patient, and the routes that need no id.
PATIENT = {("GET", "/patients/{patient_id}/journeys")}
LISTING = {("GET", "/journeys/options"), ("GET", "/journeys/active"), ("POST", "/journeys/search")} | PATIENT
START = {("POST", "/journeys")}


def test_the_route_table_is_covered_by_the_cases_of_this_file():
    assert len(ROUTES) >= 18, sorted(ROUTES)
    assert ROUTES == NAMING | LISTING | START, sorted(ROUTES ^ (NAMING | LISTING | START))
    assert {("GET", "/journeys/{journey_id}"), ("GET", "/journeys/{journey_id}/timeline"),
            ("GET", "/journeys/{journey_id}/sessions"), ("POST", "/journeys/search")} <= ROUTES  # fmt: skip


def _read_calls(w: World, j: dict[str, Any]) -> list[tuple[str, str, dict[str, Any] | None]]:
    """(method, url, body) of every read route that names journey ``j``."""
    return [
        ("GET", API + path.replace("{journey_id}", str(j["id"])), None)
        for method, path in sorted(NAMING)
        if method == "GET"
    ]


def _all_naming_calls(w: World, j: dict[str, Any], closed: dict[str, Any]) -> list[tuple[str, str, Any]]:
    calls = [c for c in _write_calls(w, j, closed) if c[1] != J] + _read_calls(w, j)
    covered = {(m, u) for m, u, _ in calls}
    assert len(covered) >= len(NAMING), (len(covered), len(NAMING))
    return calls


def _refused_as_not_found(w: World, headers: dict[str, str], calls: list[tuple[str, str, Any]]) -> None:
    for method, url, body in calls:
        r = w.client.request(method, url, json=body, headers={**headers, **key()})
        assert r.status_code == 404, (method, url, r.status_code, r.text)
        assert r.json()["error"]["code"] == "not_found", (method, url, r.text)


@pytest.fixture
def w(request: pytest.FixtureRequest) -> World:
    return request.getfixturevalue("journeys_world")  # type: ignore[no-any-return]


@pytest.fixture
def a2_world(w: World) -> tuple[World, Any, dict[str, Any], dict[str, Any]]:
    """A journey at branch A2 (patient and doctor there) and a closed one, both invented."""
    a2 = {**w.admin, BRANCH_HEADER: str(w.a2.id)}
    p = patient(w.db, w.a2, "ZJR0803", "Invented Branch Quist", "+919000072803")
    j = ok(w.start(a2, patient_id=p.id, doctor_id=w.d3.id), 201)["journey"]
    done = ok(w.start(a2, patient_id=p.id, doctor_id=w.d3.id), 201)["journey"]
    closed = ok(w.act(done["id"], "complete", {"notes": "Invented outcome", "version": done["version"]}, a2))[
        "journey"
    ]
    return w, p, j, closed


# --- The organisation case ----------------------------------------------------------------------------


def test_another_organisations_journeys_answer_not_found_on_every_route_that_names_one(w, other_world):
    j = w.started()
    done = w.started()
    closed = ok(w.act(done["id"], "complete", {"notes": "Invented outcome", "version": done["version"]}))[
        "journey"
    ]
    foreign = sign_in(w.client, other_world.users["admin"].username)
    _refused_as_not_found(w, foreign, _all_naming_calls(w, j, closed))
    # The routes that list show nothing of ours.
    assert ok(w.client.post(f"{J}/search", json={}, headers=foreign))["items"] == []
    assert ok(w.client.post(f"{J}/search", json={"status": "completed"}, headers=foreign))["total"] == 0
    error(w.client.get(f"{API}/patients/{w.p1.id}/journeys", headers=foreign), 404, "not_found")
    error(w.client.get(f"{J}/active", params={"patient_id": w.p1.id}, headers=foreign), 404, "not_found")
    options = ok(w.client.get(f"{J}/options", headers=foreign))
    assert w.cat.id not in {c["id"] for c in options["categories"]}
    assert not {w.d1.id, w.d2.id} & {d["id"] for d in options["doctors"]}
    # A start naming our patient is not found either.
    error(w.client.post(J, json=w.body(), headers={**foreign, **key()}), 404, "not_found")
    # Ours still answers.
    assert ok(w.client.get(f"{J}/{j['id']}", headers=w.admin))["journey"]["id"] == j["id"]


# --- The branch case ----------------------------------------------------------------------------------


def test_a_journey_at_a_branch_the_user_does_not_hold_answers_not_found_on_every_route(a2_world):
    w, p, j, closed = a2_world
    a1_only = w.user(permissions=[*w_codes(), "patients.view"])
    _refused_as_not_found(w, a1_only, _all_naming_calls(w, j, closed))
    error(w.client.get(f"{API}/patients/{p.id}/journeys", headers=a1_only), 404, "not_found")
    error(w.client.get(f"{J}/active", params={"patient_id": p.id, "branch_id": w.a2.id}, headers=a1_only),
          404, "not_found")  # fmt: skip
    assert ok(w.client.post(f"{J}/search", json={}, headers=a1_only))["items"] == []
    assert ok(w.client.post(f"{J}/search", json={}, headers=a1_only))["counts"]["active"] == 0
    # A journey at A1 is read by the same user; the administrator holds both branches.
    own = w.started(patient_id=w.p1.id)
    assert ok(w.client.get(f"{J}/{own['id']}", headers=a1_only))["journey"]["id"] == own["id"]
    both = ok(w.client.post(f"{J}/search", json={}, headers=w.admin))
    assert {j["id"], own["id"]} <= {i["id"] for i in both["items"]}


def test_a_start_at_a_branch_the_user_does_not_hold_is_refused_and_writes_nothing(a2_world):
    """Review #66 F2: POST /journeys has its branch case. A patient at a branch not held answers 404, as
    on every journey route; asking for a branch not held as the active branch is refused (403)."""
    w, p, j, closed = a2_world
    a1_only = w.user(permissions=[*w_codes(), "patients.view"])
    before = ok(w.client.post(f"{J}/search", json={}, headers=w.admin))["counts"]
    body = w.body(patient_id=p.id, doctor_id=w.d3.id)
    error(w.client.post(J, json=body, headers={**a1_only, **key()}), 404, "not_found")
    on_a2 = {**a1_only, BRANCH_HEADER: str(w.a2.id), **key()}
    error(w.client.post(J, json=body, headers=on_a2), 403, "branch_forbidden")
    assert ok(w.client.post(f"{J}/search", json={}, headers=w.admin))["counts"] == before
    # The same user starts a journey for a patient at the branch held.
    started = ok(w.client.post(J, json=w.body(), headers={**a1_only, **key()}), 201)["journey"]
    assert started["branch_id"] == w.a1.id


def w_codes() -> list[str]:
    """Every journey code: a user who sees and may do everything on the journeys of the branches held."""
    from app.core.permissions import PERMISSIONS

    return [c for c in PERMISSIONS if c.startswith("journeys.")] + ["appointments.manage"]


def test_a_user_holding_only_the_other_branch_reads_that_branch_and_not_ours(a2_world):
    w, p, j, closed = a2_world
    a2_user = w.gen.user(w.world.organisation, "inv.a2only", PASSWORD, roles=[w.world.roles["admin"]],
                         branches=[w.a2])  # fmt: skip
    headers = sign_in(w.client, a2_user.username)
    mine = w.started()
    assert ok(w.client.get(f"{J}/{j['id']}", headers=headers))["journey"]["id"] == j["id"]
    error(w.client.get(f"{J}/{mine['id']}", headers=headers), 404, "not_found")
    error(w.client.get(f"{API}/patients/{w.p1.id}/journeys", headers=headers), 404, "not_found")
    assert [i["id"] for i in ok(w.client.post(f"{J}/search", json={}, headers=headers))["items"]] == [j["id"]]


# --- The own-journey case -----------------------------------------------------------------------------


def test_another_doctors_journey_answers_not_found_on_every_route_for_a_user_without_view_all(w):
    theirs = w.started(doctor_id=w.d2.id)
    done = w.started(doctor_id=w.d2.id)
    closed = ok(w.act(done["id"], "complete", {"notes": "Invented outcome", "version": done["version"]}))[
        "journey"
    ]
    doctor = w.users["doctor"]  # linked to d1; holds every journey code but view_all
    _refused_as_not_found(w, doctor, _all_naming_calls(w, theirs, closed))
    # The routes that list leave it out instead.
    assert ok(w.client.get(f"{API}/patients/{w.p1.id}/journeys", headers=doctor))["items"] == []
    assert ok(w.client.get(f"{J}/active", params={"patient_id": w.p1.id}, headers=doctor))["items"] == []
    search = ok(w.client.post(f"{J}/search", json={"status": "completed"}, headers=doctor))
    assert (search["items"], search["total"], search["counts"]["completed"]) == ([], 0, 0)
    assert [d["id"] for d in ok(w.client.get(f"{J}/options", headers=doctor))["doctors"]] == [w.d1.id]
    # Start: another doctor named by this user is refused as the doctor field, not leaked as not found.
    refused = w.client.post(J, json=w.body(doctor_id=w.d2.id), headers={**doctor, **key()})
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "doctor_not_own"
    # A user who holds view_all sees it; the doctor sees their own.
    assert (
        ok(w.client.get(f"{J}/{theirs['id']}", headers=w.users["procedure_staff"]))["journey"]["id"]
        == theirs["id"]
    )
    mine = w.started(doctor_id=w.d1.id)
    assert ok(w.client.get(f"{J}/{mine['id']}", headers=doctor))["journey"]["id"] == mine["id"]


def test_a_doctor_with_no_linked_account_doctor_sees_no_journey_at_all(w):
    j = w.started()
    unlinked = w.users["unlinked_doctor"]
    _refused_as_not_found(w, unlinked, _read_calls(w, j))
    assert ok(w.client.post(f"{J}/search", json={}, headers=unlinked))["items"] == []
    assert ok(w.client.get(f"{J}/options", headers=unlinked))["doctors"] == []
