"""Isolation of the assessments and checklists modules (F-07-T4; task #74; PRD #70 req. 11; tech spec #70
§Security implications, §Contracts routes, §Testing T4; inv#2, inv#3, inv#21).

AC4: every route of both modules, read from the route table, has an organisation case and a branch case.
Another organisation's assessments, versions, pre-fills and templates, and an assessment at a branch the
user does not hold, answer 404 on every route that names one, also by guessed or huge ids; the routes that
list leave them out. A user without ``assessments.view`` is refused 403 on every assessment read.

Templates belong to the organisation, not to a branch (the clinic has one intake form): their branch case
is that a user holding one branch reads the organisation's template like any other user of it, and their
isolation is the organisation case (another organisation's user gets 404). A route added to either module
without a case here fails the coverage test. Every name, number and answer is invented (inv#8).
"""

import zlib
from typing import Any

import pytest
from fastapi.routing import APIRoute, iter_route_contexts

from app.core.ids import MAX_ID
from app.core.ratelimit import sign_in_limiter
from app.devdata.synthetic import Synthetic
from app.main import create_app
from tests.appointments_support import error, ok, patient
from tests.conftest import PASSWORD, sign_in
from tests.test_assessments import (
    API,
    BRANCH_HEADER,
    SECRET_ANSWER,
    SECRET_OBSERVATION,
    A,
    C,
    World,
    key,
    payload,
)
from tests.test_assessments import w as assessments_world  # noqa: F401


@pytest.fixture
def w(request: pytest.FixtureRequest) -> World:
    return request.getfixturevalue("assessments_world")  # type: ignore[no-any-return]


MODULES = ("app.modules.assessments.routes", "app.modules.checklists.routes")


def _module_routes() -> set[tuple[str, str]]:
    """(method, path under /api/v1) of every route whose handler lives in either module."""
    found = set()
    for ctx in iter_route_contexts(create_app().routes):
        route = ctx.original_route
        if isinstance(route, APIRoute) and route.endpoint.__module__ in MODULES:
            found.update((m, ctx.path.removeprefix(API)) for m in route.methods)
    return found


ROUTES = _module_routes()
# The routes that name an assessment: 404 for one the user may not see.
NAMING = {(m, p) for m, p in ROUTES if "{assessment_id}" in p}
# The routes that name a template: 404 for another organisation's.
TEMPLATE = {(m, p) for m, p in ROUTES if "{template_id}" in p}
PATIENT = {("GET", "/patients/{patient_id}/assessments")}
LISTING = {("GET", "/assessments/options"), ("GET", "/checklists")} | PATIENT
# The routes that name a visit or a source assessment in the body, and the template create.
CREATE = {("POST", "/assessments"), ("POST", "/assessments/carry-forward"), ("POST", "/checklists")}
READS = {(m, p) for m, p in ROUTES if m == "GET" and p.startswith("/assessments")} | PATIENT


def test_the_route_table_is_covered_by_the_cases_of_this_file():
    assert len(ROUTES) >= 14, sorted(ROUTES)
    assert ROUTES == NAMING | TEMPLATE | LISTING | CREATE, sorted(
        ROUTES ^ (NAMING | TEMPLATE | LISTING | CREATE)
    )
    assert {
        ("GET", "/assessments/{assessment_id}"),
        ("GET", "/assessments/{assessment_id}/versions/{number}"),
        ("GET", "/assessments/{assessment_id}/prefill"),
        ("POST", "/assessments/{assessment_id}/versions"),
        ("GET", "/checklists/{template_id}"),
        ("PUT", "/checklists/{template_id}/versions/current"),
    } <= ROUTES
    assert not [r for r in ROUTES if r[0] == "DELETE"]


def _body(w: World, method: str, path: str, a: dict[str, Any], current: dict[str, Any]) -> Any:
    if path == "/assessments/{assessment_id}/versions":
        values = {
            k: v
            for k, v in w.body(w.visit(w.p2), current).items()
            if k not in ("visit_id", "template_version_id", "template_version")
        }
        return {**values, "version": a["version"]}
    if path == "/checklists/{template_id}":
        return {"name": "Invented Renamed", "version": 1}
    if path == "/checklists/{template_id}/versions/current":
        return {"version": current["version"], "questions": payload(current)}
    return None


def _naming_calls(
    w: World, a: dict[str, Any], current: dict[str, Any], *, assessment_id: int | None = None
) -> list[tuple[str, str, Any]]:
    """(method, url, body) of every route that names assessment ``a`` (or ``assessment_id``)."""
    found = assessment_id if assessment_id is not None else a["id"]
    calls = [
        (
            m,
            API + p.replace("{assessment_id}", str(found)).replace("{number}", "1"),
            _body(w, m, p, a, current),
        )
        for m, p in sorted(NAMING)
    ]
    assert len(calls) == len(NAMING)
    return calls


def _template_calls(w: World, template_id: int, current: dict[str, Any]) -> list[tuple[str, str, Any]]:
    return [
        (
            m,
            API + p.replace("{template_id}", str(template_id)).replace("{number}", "1"),
            _body(w, m, p, {}, current),
        )
        for m, p in sorted(TEMPLATE)
    ]


def _refused_as_not_found(w: World, headers: dict[str, str], calls: list[tuple[str, str, Any]]) -> None:
    for method, url, body in calls:
        r = w.client.request(method, url, json=body, headers={**headers, **key()})
        assert r.status_code == 404, (method, url, r.status_code, r.text)
        assert r.json()["error"]["code"] == "not_found", (method, url, r.text)
        for secret in (SECRET_ANSWER, SECRET_OBSERVATION):
            assert secret not in r.text


def _user(w: World, username: str, permissions: list[str], branches: list[Any]) -> dict[str, str]:
    gen = Synthetic(w.db, seed=zlib.crc32(username.encode()) % 10_000 + 200)
    role = gen.role(w.world.organisation, f"invented_{username.replace('.', '_')}", permissions)
    made = gen.user(w.world.organisation, username, PASSWORD, roles=[role], branches=branches)
    sign_in_limiter.reset()
    return sign_in(w.client, made.username)


EVERY = [
    "assessments.view",
    "assessments.fill",
    "assessments.update",
    "checklists.manage",
    "admin.settings.view",
    "patients.view",
]


@pytest.fixture
def made(w: World) -> dict[str, Any]:
    return w.filled(w.visit(w.p1))


# --- The organisation case ------------------------------------------------------------------------------


def test_another_organisations_records_answer_not_found_on_every_route_that_names_one(w, made, other_world):
    current = w.current()
    foreign = sign_in(w.client, other_world.users["admin"].username)
    _refused_as_not_found(w, foreign, _naming_calls(w, made, current))
    _refused_as_not_found(w, foreign, _template_calls(w, w.template_id, current))
    error(w.client.get(f"{API}/patients/{w.p1.id}/assessments", headers=foreign), 404, "not_found")
    # The routes that list show nothing of ours.
    assert ok(w.client.get(C, headers=foreign))["items"] == []
    options = ok(w.client.get(f"{A}/options", headers=foreign))
    assert options["template"] is None
    assert w.concern.id not in {c["id"] for c in options["concerns"]}
    assert w.area.id not in {c["id"] for c in options["areas"]}
    assert w.cat.id not in {c["id"] for c in options["treatment_categories"]}
    # A fill or a No change naming our visit or assessment is not found either.
    visit = w.visit(w.p1)
    error(w.client.post(A, json=w.body(visit), headers={**foreign, **key()}), 404, "not_found")
    carry = {"visit_id": visit.id, "from_assessment_id": made["id"]}
    error(w.client.post(f"{A}/carry-forward", json=carry, headers={**foreign, **key()}), 404, "not_found")
    # Their own template of the same use is theirs: ours does not take the use from them.
    theirs = ok(
        w.client.post(C, json={"name": "Invented Their Intake", "use": "reception_intake"},
                      headers={**foreign, **key()}), 201,
    )["template"]  # fmt: skip
    assert theirs["id"] != w.template_id
    assert [t["id"] for t in ok(w.client.get(C, headers=w.admin))["items"]] == [w.template_id]
    # Ours still answers.
    assert ok(w.client.get(f"{A}/{made['id']}", headers=w.admin))["assessment"]["id"] == made["id"]
    assert ok(w.client.get(f"{C}/{w.template_id}", headers=w.admin))["template"]["id"] == w.template_id


def test_guessed_and_huge_ids_answer_not_found(w, made):
    current = w.current()
    for guessed in (made["id"] + 100_000, MAX_ID, 10**20):
        _refused_as_not_found(w, w.admin, _naming_calls(w, made, current, assessment_id=guessed))
    for guessed in (w.template_id + 100_000, MAX_ID, 10**20):
        _refused_as_not_found(w, w.admin, _template_calls(w, guessed, current))
    error(w.client.get(f"{API}/patients/{MAX_ID}/assessments", headers=w.admin), 404, "not_found")
    error(w.client.get(f"{A}/{made['id']}/versions/{10**20}", headers=w.admin), 404, "not_found")
    error(w.client.get(f"{C}/{w.template_id}/versions/{MAX_ID}", headers=w.admin), 404, "not_found")


# --- The branch case ------------------------------------------------------------------------------------


@pytest.fixture
def at_a2(w: World) -> tuple[Any, dict[str, Any], dict[str, Any]]:
    """An invented patient of branch A2 assessed there, and an assessment of A1's patient on a visit at A2."""
    on_a2 = {**w.users["reception"], BRANCH_HEADER: str(w.a2.id)}
    p = patient(w.db, w.a2, "ZAS0803", "Invented Branch Quell", "+919000072803")
    theirs = w.filled(w.visit(p, branch=w.a2), on_a2)
    visiting = w.filled(w.visit(w.p1, branch=w.a2), on_a2)
    return p, theirs, visiting


def test_an_assessment_at_a_branch_the_user_does_not_hold_answers_not_found_on_every_route(w, at_a2):
    p, theirs, visiting = at_a2
    a1_only = _user(w, "inv.asi.a1only", EVERY, [w.a1])
    current = w.current()
    for a in (theirs, visiting):
        _refused_as_not_found(w, a1_only, _naming_calls(w, a, current))
    error(w.client.get(f"{API}/patients/{p.id}/assessments", headers=a1_only), 404, "not_found")
    # A1's patient's assessment on a visit at A2 is left out of the panel of a user holding A1 only.
    body = ok(w.client.get(f"{API}/patients/{w.p1.id}/assessments", headers=a1_only))
    assert body["latest"] is None and body["items"] == [] and body["total"] == 0
    # A fill or a No change on a visit at A2 is not found.
    visit = w.visit(p, branch=w.a2)
    error(w.client.post(A, json=w.body(visit), headers={**a1_only, **key()}), 404, "not_found")
    carry = {"visit_id": visit.id, "from_assessment_id": theirs["id"]}
    error(w.client.post(f"{A}/carry-forward", json=carry, headers={**a1_only, **key()}), 404, "not_found")
    # The same user reads A1's records; a user of both branches reads A2's.
    mine = w.filled(w.visit(w.p1))
    assert ok(w.client.get(f"{A}/{mine['id']}", headers=a1_only))["assessment"]["id"] == mine["id"]
    for a in (theirs, visiting):
        assert ok(w.client.get(f"{A}/{a['id']}", headers=w.users["doctor"]))["assessment"]["id"] == a["id"]


def test_a_user_holding_only_the_other_branch_reads_that_branch_and_not_ours(w, made, at_a2):
    p, theirs, visiting = at_a2
    a2_only = _user(w, "inv.asi.a2only", EVERY, [w.a2])
    assert ok(w.client.get(f"{A}/{theirs['id']}", headers=a2_only))["assessment"]["id"] == theirs["id"]
    _refused_as_not_found(w, a2_only, _naming_calls(w, made, w.current()))
    error(w.client.get(f"{API}/patients/{w.p1.id}/assessments", headers=a2_only), 404, "not_found")


def test_templates_belong_to_the_organisation_so_a_one_branch_user_reads_the_same_template(w):
    """The branch case of the template routes: templates have no branch. A user holding one branch reads
    and lists the organisation's template; another organisation's user does not (organisation case)."""
    for branch in (w.a1, w.a2):
        one = _user(w, f"inv.asi.tpl{branch.id}", ["admin.settings.view", "assessments.view"], [branch])
        assert [t["id"] for t in ok(w.client.get(C, headers=one))["items"]] == [w.template_id]
        assert ok(w.client.get(f"{C}/{w.template_id}", headers=one))["template"]["id"] == w.template_id
        assert ok(w.client.get(f"{A}/options", headers=one))["template"]["template_id"] == w.template_id


# --- Rights: 403 without the code ------------------------------------------------------------------------


def test_a_user_without_assessments_view_is_refused_on_every_assessment_read(w, made):
    none = _user(w, "inv.asi.noview", ["patients.view", "journeys.view"], [w.a1, w.a2])
    urls = {
        ("GET", "/assessments/options"): f"{A}/options",
        ("GET", "/patients/{patient_id}/assessments"): f"{API}/patients/{w.p1.id}/assessments",
        ("GET", "/assessments/{assessment_id}"): f"{A}/{made['id']}",
        ("GET", "/assessments/{assessment_id}/versions/{number}"): f"{A}/{made['id']}/versions/1",
        ("GET", "/assessments/{assessment_id}/prefill"): f"{A}/{made['id']}/prefill",
    }
    assert set(urls) == READS
    for url in urls.values():
        r = w.client.get(url, headers=none)
        error(r, 403, "forbidden")
        assert SECRET_ANSWER not in r.text and SECRET_OBSERVATION not in r.text
    for url in (C, f"{C}/{w.template_id}", f"{C}/{w.template_id}/versions/1"):
        error(w.client.get(url, headers=none), 403, "forbidden")
    # Review #74 F1: a user holding fill but not view is refused every read, the pre-fill included, and
    # no observation or free-text answer reaches the body.
    fill_only = _user(w, "inv.asi.fillonly", ["assessments.fill", "patients.view"], [w.a1, w.a2])
    for url in urls.values():
        r = w.client.get(url, headers=fill_only)
        error(r, 403, "forbidden")
        assert SECRET_ANSWER not in r.text and SECRET_OBSERVATION not in r.text


def test_each_read_route_declares_its_permission():
    from tests.test_assessments import _rule

    found = {}
    for ctx in iter_route_contexts(create_app().routes):
        route = ctx.original_route
        if isinstance(route, APIRoute) and route.endpoint.__module__ == MODULES[0] and "GET" in route.methods:
            found[ctx.path.removeprefix(API)] = _rule(route)
    assert found == {
        "/assessments/options": ("permission", "assessments.view"),
        "/patients/{patient_id}/assessments": ("permission", "assessments.view"),
        "/assessments/{assessment_id}": ("permission", "assessments.view"),
        "/assessments/{assessment_id}/versions/{number}": ("permission", "assessments.view"),
        "/assessments/{assessment_id}/prefill": ("permission", "assessments.fill"),
    }
