"""Lock-out guard under concurrency (Verify repair R2; F-02-T03; PRD req. 9).

Two guarded changes in one organisation that each leave the other's administrator in place must
not both commit (write-skew under READ COMMITTED). The guard locks the organisation row, so the
second change waits for the first and then sees its result. The lock must not conflict with the
key-share lock PostgreSQL takes on the organisation for every insert of a row that refers to it
(sessions, audit rows, any organisation-scoped row), or ordinary requests deadlock with a guarded
change.

Unlike the other tests these need real concurrent transactions, so their data is committed to the
test database (audit off, so nothing append-only is written) and deleted again at the end. Every
session has its own connection, so the backend watched for lock waits is the one doing the work,
and the lock timeout set on it never leaks into the pool. All names are invented.
"""

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from sqlalchemy import Connection, delete, select, text
from sqlalchemy.orm import Session

from app.core.errors import Conflict
from app.core.permissions import PERMISSIONS
from app.devdata.synthetic import Synthetic
from app.modules.access.guard import ADMIN_CODES, admin_must_remain
from app.modules.access.models import AppUser, Permission, Role, RolePermission, UserBranch, UserRole
from app.modules.audit.models import AuditLog
from app.modules.org.models import Organisation
from tests.conftest import PASSWORD

WAIT_SECONDS = 5.0
JOIN_SECONDS = 15.0


@pytest.fixture(autouse=True)
def _warm_pool(engine):
    """Leave several idle connections in the pool first, so a session that is not pinned to its
    own connection would pick a different backend from one statement to the next."""
    conns = [engine.connect() for _ in range(4)]
    for conn in conns:
        conn.close()


@contextmanager
def _own_session(engine) -> Iterator[Session]:
    """A session on a dedicated connection with a lock timeout, so nothing here can hang."""
    conn: Connection = engine.connect()
    conn.execute(text("SET lock_timeout = '10s'"))
    conn.commit()
    session = Session(bind=conn, expire_on_commit=False)
    session.info["audit_disabled"] = True
    try:
        yield session
    finally:
        session.rollback()
        session.close()
        conn.rollback()
        conn.execute(text("RESET lock_timeout"))
        conn.commit()
        conn.close()


def _pid(session: Session) -> int:
    return int(session.scalar(text("SELECT pg_backend_pid()")) or 0)


@contextmanager
def _committed_organisation(engine) -> Iterator[tuple[int, int, int]]:
    """An organisation with two administrators, A and B, committed; removed afterwards."""
    with _own_session(engine) as setup:
        added_codes: list[str] = []
        org_id: int | None = None
        try:
            existing = set(setup.scalars(select(Permission.code).where(Permission.code.in_(ADMIN_CODES))))
            for code in ADMIN_CODES:
                if code not in existing:
                    module, description = PERMISSIONS[code]
                    setup.add(Permission(code=code, module=module, description=description))
                    added_codes.append(code)
            setup.flush()
            gen = Synthetic(setup, seed=99)
            org = gen.organisation("LOCKX")
            org_id = org.id
            role = gen.role(org, "invented_lock_admin", list(ADMIN_CODES))
            a = gen.user(org, "lockx.admina", PASSWORD, roles=[role], branches=[], all_branches=True)
            b = gen.user(org, "lockx.adminb", PASSWORD, roles=[role], branches=[], all_branches=True)
            setup.commit()
            yield org_id, a.id, b.id
        finally:
            setup.rollback()
            if org_id is not None:
                assert setup.scalar(select(AuditLog.id).where(AuditLog.organisation_id == org_id)) is None
                for model in (UserRole, UserBranch, RolePermission, Role, AppUser):
                    setup.execute(delete(model).where(model.organisation_id == org_id))
                setup.execute(delete(Organisation).where(Organisation.id == org_id))
            if added_codes:
                setup.execute(delete(Permission).where(Permission.code.in_(added_codes)))
            setup.commit()


def _waits_on_a_lock(engine, pid_ready: threading.Event, pid: list[int]) -> bool:
    """True once the backend the worker reported is waiting on a lock."""
    if not pid_ready.wait(WAIT_SECONDS):
        return False
    deadline = time.monotonic() + WAIT_SECONDS
    with engine.connect() as watcher:
        while time.monotonic() < deadline:
            kind = watcher.execute(
                text("SELECT wait_event_type FROM pg_stat_activity WHERE pid = :pid"), {"pid": pid[0]}
            ).scalar()
            watcher.rollback()
            if kind == "Lock":
                return True
            time.sleep(0.05)
    return False


def _outcome(exc: Exception) -> str:
    if isinstance(exc, Conflict):
        return exc.code
    return type(getattr(exc, "orig", None) or exc).__name__


def test_concurrent_guarded_changes_cannot_both_remove_an_administrator(engine):
    with (
        _committed_organisation(engine) as (org_id, admin_a, admin_b),
        _own_session(engine) as first,
        _own_session(engine) as second,
    ):
        outcome: dict[str, str] = {}
        pid: list[int] = []
        pid_ready = threading.Event()

        # Session 1 blocks admin B inside a guarded change: A still remains, so it passes.
        with admin_must_remain(first, org_id):
            first.get_one(AppUser, admin_b).is_blocked = True
        # ... and keeps its transaction open.

        def block_a() -> None:
            try:
                pid.append(_pid(second))  # inside the transaction that does the change
                pid_ready.set()
                with admin_must_remain(second, org_id):
                    second.get_one(AppUser, admin_a).is_blocked = True
                second.commit()
                outcome["second"] = "committed"
            except Exception as exc:
                second.rollback()
                outcome["second"] = _outcome(exc)

        worker = threading.Thread(target=block_a, daemon=True)
        worker.start()
        try:
            waited = _waits_on_a_lock(engine, pid_ready, pid)
            assert waited, f"the second guarded change did not wait for the first: {outcome}"
            assert worker.is_alive()
            first.commit()
        finally:
            first.rollback()
            worker.join(JOIN_SECONDS)
        assert not worker.is_alive(), "the second guarded change never finished"
        assert outcome["second"] == "last_administrator"

        with _own_session(engine) as check:
            assert check.get_one(AppUser, admin_b).is_blocked is True
            assert check.get_one(AppUser, admin_a).is_blocked is False


def test_the_guard_lock_does_not_deadlock_with_inserts_that_refer_to_the_organisation(engine):
    """Review finding T1: a request holds a user row (sign-in refresh, password reset) and then
    inserts a row with the organisation's id (a session, an audit row); a guarded change holds the
    organisation lock and waits for that user row. Both must finish, neither as a deadlock."""
    with (
        _committed_organisation(engine) as (org_id, _admin_a, admin_b),
        _own_session(engine) as other,
        _own_session(engine) as guarded,
    ):
        outcome: dict[str, str] = {}
        pid: list[int] = []
        pid_ready = threading.Event()

        # The other request locks user B's row ...
        other.scalar(select(AppUser).where(AppUser.id == admin_b).with_for_update())

        def block_b() -> None:
            try:
                pid.append(_pid(guarded))
                pid_ready.set()
                with admin_must_remain(guarded, org_id):
                    guarded.get_one(AppUser, admin_b).is_blocked = True  # waits for the row
                guarded.commit()
                outcome["guarded"] = "ok"
            except Exception as exc:
                guarded.rollback()
                outcome["guarded"] = _outcome(exc)

        worker = threading.Thread(target=block_b, daemon=True)
        worker.start()
        try:
            assert _waits_on_a_lock(engine, pid_ready, pid), f"the guarded change did not wait: {outcome}"
            # ... then inserts a row that refers to the organisation (key-share lock on it).
            try:
                other.add(Role(organisation_id=org_id, code="invented_fk_probe", name="Invented Probe"))
                other.flush()
                other.commit()
                outcome["other"] = "ok"
            except Exception as exc:
                other.rollback()
                outcome["other"] = _outcome(exc)
        finally:
            other.rollback()
            worker.join(JOIN_SECONDS)
        assert not worker.is_alive(), "the guarded change never finished"
        assert outcome == {"guarded": "ok", "other": "ok"}
