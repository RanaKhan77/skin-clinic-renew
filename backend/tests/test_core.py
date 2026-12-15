"""Configuration, error format, health, versioning and repeated requests (F-01-T01, T02; NFR-006)."""

import os

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm.exc import StaleDataError

from app.core import config
from app.core.errors import AppError, Conflict, install_error_handlers
from app.core.idempotency import run_once
from app.core.request_context import Actor
from app.core.versioning import check_version
from app.modules.org.models import Branch


def test_refuses_to_start_without_database_address(monkeypatch, tmp_path):
    monkeypatch.delenv("SQLALCHEMY_DATABASE_URI", raising=False)
    monkeypatch.chdir(tmp_path)  # no .env here
    config.get_settings.cache_clear()
    try:
        with pytest.raises(config.ConfigError, match="SQLALCHEMY_DATABASE_URI"):
            config.get_settings()
    finally:
        monkeypatch.undo()
        config.get_settings.cache_clear()
        assert os.environ["SQLALCHEMY_DATABASE_URI"]


def test_health_reports_database(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200 and r.json()["checks"]["database"] == "ok"
    assert r.headers["X-Request-ID"]


def test_unknown_route_uses_the_error_format(client):
    body = client.get("/api/v1/no-such-thing").json()
    assert body["error"]["code"] == "not_found" and "request_id" in body["error"]


def test_validation_error_names_the_field(client):
    r = client.post("/api/v1/auth/login", json={"login": "someone"})
    assert r.status_code == 422
    assert r.json()["error"] == {**r.json()["error"], "code": "validation_error", "field": "password"}


def test_unexpected_error_hides_internals():
    app = FastAPI()
    install_error_handlers(app)

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("internal detail: table xyz")

    r = TestClient(app, raise_server_exceptions=False).get("/boom")
    assert r.status_code == 500 and "xyz" not in r.text and r.json()["error"]["code"] == "server_error"


def test_outdated_copy_is_refused(db, world):
    branch = world.branches[0]
    with pytest.raises(Conflict):
        check_version(branch, branch.version - 1 if branch.version > 1 else branch.version + 1)
    check_version(branch, branch.version)


def test_concurrent_save_raises_stale_error(db, world, engine):
    branch = world.branches[0]
    # Another user saves first: bump the version underneath this session.
    db.execute(Branch.__table__.update().where(Branch.id == branch.id).values(version=branch.version + 1))
    branch.name = "Changed here"
    with pytest.raises(StaleDataError):
        db.flush()
    db.rollback()


def _actor(world) -> Actor:
    admin = world.users["admin"]
    return Actor(admin.id, admin.organisation_id, frozenset(), True, None)


def test_repeated_request_returns_the_first_result(db, world):
    actor = _actor(world)
    calls = []

    def action():
        calls.append(1)
        return {"id": len(calls)}

    first = run_once(db, actor, "key-12345678", "POST /things", {"a": 1}, action)
    second = run_once(db, actor, "key-12345678", "POST /things", {"a": 1}, action)
    assert first.body == second.body and len(calls) == 1
    assert second.headers["Idempotent-Replay"] == "true"


def test_same_request_id_with_a_different_body_is_refused(db, world):
    actor = _actor(world)
    run_once(db, actor, "key-abcdefgh", "POST /things", {"a": 1}, lambda: {"ok": True})
    with pytest.raises(Conflict):
        run_once(db, actor, "key-abcdefgh", "POST /things", {"a": 2}, lambda: {"ok": True})


def test_request_id_is_required(db, world):
    with pytest.raises(AppError):
        run_once(db, _actor(world), None, "POST /things", {}, lambda: {})
