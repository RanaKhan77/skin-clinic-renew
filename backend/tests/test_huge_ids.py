"""Ids beyond the database range (F-04 Verify R5; TR-BE-03 one error format, no server errors).

Every route of the application that takes an integer id in its path is called with an id far past
the bigint range; none may answer a server error. All data is invented.
"""

import uuid

import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import sign_in

HUGE = 10**20  # past 2**63 - 1, the largest bigint
# A valid value for the text path parameters, so the request reaches the id.
TEXT_VALUES = {"master": "genders", "key": "invented.key", "token": "invented-token"}


def _int_routes() -> list[tuple[str, str]]:
    found = []
    for ctx in iter_route_contexts(create_app().routes):
        route = ctx.original_route
        if not isinstance(route, APIRoute):
            continue
        params = route.dependant.path_params + [
            f for f in route.dependant.query_params if f.field_info.is_required()
        ]
        if not any(f.field_info.annotation is int for f in params):
            continue
        path = ctx.path
        query = []
        for f in route.dependant.path_params:
            value = HUGE if f.field_info.annotation is int else TEXT_VALUES.get(f.name, "invented")
            path = path.replace("{" + f.name + "}", str(value))
        for f in route.dependant.query_params:
            if f.field_info.is_required() and f.field_info.annotation is int:
                query.append(f"{f.name}={HUGE}")
        url = path + ("?" + "&".join(query) if query else "")
        found.extend((method, url) for method in sorted(route.methods))
    return found


INT_ROUTES = _int_routes()


def test_the_sweep_finds_the_id_routes():
    paths = {url for _, url in INT_ROUTES}
    assert len(INT_ROUTES) >= 25, INT_ROUTES
    assert f"/api/v1/admin/masters/genders/{HUGE}" in paths
    assert f"/api/v1/admin/users/{HUGE}" in paths


@pytest.mark.parametrize(("method", "url"), INT_ROUTES)
def test_a_huge_id_never_answers_a_server_error(method, url, app, world):
    with TestClient(app, base_url="http://testserver", raise_server_exceptions=False) as client:
        headers = sign_in(client, world.users["admin"].username)
        headers["Idempotency-Key"] = uuid.uuid4().hex
        body = {} if method in ("POST", "PUT", "PATCH") else None
        r = client.request(method, url, headers=headers, json=body)
        assert r.status_code < 500, (method, url, r.status_code, r.text)
        if r.status_code == 404:
            assert r.json()["error"]["code"] in ("not_found", "unknown_reference")
            assert str(HUGE) not in r.text


@pytest.mark.parametrize("child", ["branches", "user"])
def test_a_huge_id_in_a_body_never_answers_a_server_error(child, app, world):
    """A body id past the range is refused as a value, not a server error (Verify R5)."""
    api = "/api/v1/admin/masters"
    with TestClient(app, base_url="http://testserver", raise_server_exceptions=False) as client:
        headers = sign_in(client, world.users["admin"].username)
        made = client.post(
            f"{api}/doctors",
            headers={**headers, "Idempotency-Key": uuid.uuid4().hex},
            json={"name": "Dr Invented Range"},
        )
        assert made.status_code == 201, made.text
        doctor = made.json()
        body = {"version": doctor["version"]}
        body.update({"branch_ids": [HUGE]} if child == "branches" else {"user_id": HUGE})
        r = client.put(f"{api}/doctors/{doctor['id']}/{child}", headers=headers, json=body)
        assert r.status_code == 422, (r.status_code, r.text)
        assert r.json()["error"]["code"] == "out_of_range"
        assert str(HUGE) not in r.text
