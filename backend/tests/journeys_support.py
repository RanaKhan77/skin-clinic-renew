"""Shared support of the journey race tests (F-10; review #65 F3): a session of its own on a real
connection, and a race of two real sessions where the second waits on the first's lock. Used by
``tests/test_journey_link.py`` and ``tests/test_journey_sessions.py``; behaviour unchanged from where
they were first written."""

import threading
import time as clock
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import Connection, text
from sqlalchemy.orm import Session

from app.core.errors import AppError

WAIT_SECONDS = 5.0
JOIN_SECONDS = 15.0


@contextmanager
def own_session(engine) -> Iterator[Session]:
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


def _attempt(action: Callable[[], Any]) -> tuple[str, Any]:
    try:
        return "ok", action()
    except Exception as exc:  # the outcome is what the test compares
        code = exc.code if isinstance(exc, AppError) else type(getattr(exc, "orig", None) or exc).__name__
        return code, None


def race(
    engine, c: Any, first: Callable[[Session], Any], second: Callable[[Session], Any]
) -> tuple[str, str, bool, Any]:
    """Session 1 runs ``first`` and keeps its transaction open; session 2 runs ``second`` and should
    wait on a lock. Then session 1 commits. Returns both outcomes, whether session 2 waited and its
    result."""
    with own_session(engine) as one, own_session(engine) as two:
        one.info["actor"] = two.info["actor"] = c.actor
        first_outcome, _ = _attempt(lambda: first(one))
        result: dict[str, Any] = {}
        pid: list[int] = []
        ready = threading.Event()

        def run() -> None:
            pid.append(int(two.scalar(text("SELECT pg_backend_pid()")) or 0))
            ready.set()
            outcome, value = _attempt(lambda: second(two))
            if outcome == "ok":
                outcome, _ = _attempt(two.commit)
            else:
                two.rollback()
            result["outcome"], result["value"] = outcome, value

        worker = threading.Thread(target=run, daemon=True)
        worker.start()
        waited = False
        try:
            if ready.wait(WAIT_SECONDS):
                deadline = clock.monotonic() + WAIT_SECONDS
                with engine.connect() as watcher:
                    while clock.monotonic() < deadline and worker.is_alive():
                        kind = watcher.execute(
                            text("SELECT wait_event_type FROM pg_stat_activity WHERE pid = :pid"),
                            {"pid": pid[0]},
                        ).scalar()
                        watcher.rollback()
                        if kind == "Lock":
                            waited = True
                            break
                        clock.sleep(0.02)
            if first_outcome == "ok":
                one.commit()
        finally:
            one.rollback()
            worker.join(JOIN_SECONDS)
        assert not worker.is_alive(), "the second request never finished"
        return first_outcome, result["outcome"], waited, result["value"]
