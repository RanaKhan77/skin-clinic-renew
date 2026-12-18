"""Test harness (F-01-T10). Uses the database in TEST_DATABASE_URI, rebuilt from the migrations at the
start of every run; each test runs in a transaction that is rolled back. All data is invented.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.dotenv_shim import read_env

_env = read_env(Path(__file__).resolve().parents[1] / ".env")
TEST_URI = os.environ.get("TEST_DATABASE_URI") or _env.get("TEST_DATABASE_URI")
if not TEST_URI:
    raise RuntimeError("Set TEST_DATABASE_URI (a database whose name ends in _test) to run the tests.")
if not TEST_URI.rsplit("/", 1)[-1].endswith("_test"):
    raise RuntimeError("Refusing to run: TEST_DATABASE_URI must point at a database named *_test.")
os.environ["SQLALCHEMY_DATABASE_URI"] = TEST_URI
os.environ["ENVIRONMENT"] = "test"
os.environ.setdefault("JWT_SECRET", _env.get("JWT_SECRET") or "test-secret-" + "x" * 40)

from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from alembic import command  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.db import _normalise, get_db  # noqa: E402
from app.core.ratelimit import sign_in_limiter  # noqa: E402
from app.devdata.synthetic import Synthetic, SyntheticWorld  # noqa: E402
from app.main import create_app  # noqa: E402

PASSWORD = "Test-pass-2026"
BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def engine():
    get_settings.cache_clear()
    eng = create_engine(
        _normalise(TEST_URI), connect_args={"options": "-c timezone=UTC"}, hide_parameters=True
    )
    with eng.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.attributes["database_uri"] = _normalise(TEST_URI)
    command.upgrade(cfg, "head")
    yield eng
    eng.dispose()


@pytest.fixture
def db(engine) -> Iterator[Session]:
    connection = engine.connect()
    outer = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False)
    try:
        yield session
    finally:
        session.close()
        outer.rollback()
        connection.close()


@pytest.fixture(autouse=True)
def _reset_limiter():
    sign_in_limiter.reset()
    yield
    sign_in_limiter.reset()


@pytest.fixture
def app(db):
    application = create_app()

    def _db() -> Iterator[Session]:
        yield db

    application.dependency_overrides[get_db] = _db
    return application


@pytest.fixture
def storage(app, tmp_path):
    from app.modules.files.storage import LocalDiskStorage, get_storage

    disk = LocalDiskStorage(tmp_path / "files")
    app.dependency_overrides[get_storage] = lambda: disk
    return disk


@pytest.fixture
def client(app) -> Iterator[TestClient]:
    with TestClient(app, base_url="http://testserver") as c:
        yield c


@pytest.fixture
def world(db) -> SyntheticWorld:
    return Synthetic(db, seed=1).world("ORGA", password=PASSWORD, branch_count=2)


@pytest.fixture
def other_world(db, world) -> SyntheticWorld:
    return Synthetic(db, seed=2).world("ORGB", password=PASSWORD, branch_count=1)


def sign_in(client: TestClient, username: str, password: str = PASSWORD) -> dict[str, str]:
    r = client.post("/api/v1/auth/login", json={"login": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def set_setting(db):
    """Store a setting value directly (F-03): replaces the old monkeypatching of the stub's
    defaults. Writes a ``setting_value`` row in the test transaction without the change checks, so a
    test can also store a value the screen would refuse (for example an expired link time)."""

    def _set(
        key: str,
        value,
        *,
        organisation_id: int,
        branch_id: int | None = None,
        role_id: int | None = None,
        user_id: int | None = None,
    ):
        from app.modules.settings.catalogue import CATALOGUE
        from app.modules.settings.models import SettingValue

        row = SettingValue(
            organisation_id=organisation_id,
            key=key,
            scope=CATALOGUE[key].scope,
            branch_id=branch_id,
            role_id=role_id,
            user_id=user_id,
            value=value,
        )
        db.add(row)
        db.flush()
        return row

    return _set


@pytest.fixture
def setting_default(monkeypatch):
    """Change a catalogue default for one test: for settings read without an organisation (the
    backup job, the per-address sign-in limit), whose value is the registry default."""
    import dataclasses

    def _set(key: str, value) -> None:
        from app.modules.settings.catalogue import CATALOGUE

        monkeypatch.setitem(CATALOGUE, key, dataclasses.replace(CATALOGUE[key], default=value))

    return _set
