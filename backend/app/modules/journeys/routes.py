"""Journeys API (F-10-T1: start, edit, hold, resume, complete, discontinue, reopen and notes; F-10-T3:
complete a session, record a session without an appointment, undo a completion; tech spec #62
§Contracts, routes).

Every route declares one access rule (inv#3); a status move's rule is the permission its entry in
``rules.MOVES`` names, so Completed (``journeys.close``) and Discontinued (``journeys.cancel``) can be
granted apart. Creates and status actions take an ``Idempotency-Key``; changes to an existing journey
carry its ``version`` (inv#11). Every write answers 409 ``journeys_disabled`` while the switch is off
at the journey's branch. There is no delete route (inv#5); notes are never edited.
"""

from typing import Any

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.idempotency import HEADER, run_once
from app.core.permissions import require, require_any
from app.core.request_context import Actor
from app.modules.journeys import reads, rules, service, sessions
from app.modules.journeys.schemas import (
    CloseIn,
    EditIn,
    NoteIn,
    RecordSessionIn,
    ReopenIn,
    SearchIn,
    StartIn,
    UndoSessionIn,
    VersionIn,
)

router = APIRouter(tags=["journeys"])
CREATE = "journeys.create"
EDIT = "journeys.edit"
NOTES_CREATE = "journeys.notes.create"
VIEW = "journeys.view"
SESSIONS_VIEW = "journeys.sessions.view"


def _move(
    db: Session, actor: Actor, journey_id: int, action: str, body: BaseModel, key: str | None
) -> JSONResponse:
    return run_once(
        db, actor, key, f"POST /journeys/{journey_id}/{action}", body.model_dump(mode="json"),
        lambda: service.change_status(db, actor, journey_id, action, body),  # type: ignore[arg-type]
        status_code=200,
    )  # fmt: skip


# --- Reads (F-10-T4; every read answers while the switch is off, narrowed by the own-journey rule) -------
# The fixed paths come before ``/journeys/{journey_id}``.


@router.get("/journeys/options")
def options(actor: Actor = require(VIEW), db: Session = Depends(get_db)) -> dict[str, Any]:
    return reads.options(db, actor)


@router.get("/journeys/active")
def active(
    patient_id: int,
    branch_id: int | None = None,
    actor: Actor = require_any(VIEW, "appointments.manage"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return reads.active_for_booking(db, actor, patient_id, branch_id)


@router.post("/journeys/search")
def search(body: SearchIn, actor: Actor = require(VIEW), db: Session = Depends(get_db)) -> dict[str, Any]:
    return reads.search(db, actor, body)


@router.get("/patients/{patient_id}/journeys")
def patient_journeys(
    patient_id: int, actor: Actor = require(VIEW), db: Session = Depends(get_db)
) -> dict[str, Any]:
    return reads.patient_cards(db, actor, patient_id)


@router.get("/journeys/{journey_id}")
def detail(journey_id: int, actor: Actor = require(VIEW), db: Session = Depends(get_db)) -> dict[str, Any]:
    return reads.detail(db, actor, journey_id)


@router.get("/journeys/{journey_id}/timeline")
def timeline(
    journey_id: int,
    page: int = Query(default=1, ge=1, le=1000),
    actor: Actor = require(VIEW),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return reads.timeline(db, actor, journey_id, page)


@router.get("/journeys/{journey_id}/sessions")
def session_list(
    journey_id: int, actor: Actor = require(SESSIONS_VIEW), db: Session = Depends(get_db)
) -> dict[str, Any]:
    return reads.session_list(db, actor, journey_id)


@router.post("/journeys", status_code=201)
def start(
    body: StartIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(CREATE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, "POST /journeys", body.model_dump(mode="json"),
        lambda: service.start(db, actor, body),
    )  # fmt: skip


@router.patch("/journeys/{journey_id}")
def edit(
    journey_id: int, body: EditIn, actor: Actor = require(EDIT), db: Session = Depends(get_db)
) -> dict[str, Any]:
    result = service.edit(db, actor, journey_id, body)
    db.commit()
    return result


@router.post("/journeys/{journey_id}/hold")
def hold(
    journey_id: int,
    body: VersionIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(rules.MOVES["hold"].permission),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return _move(db, actor, journey_id, "hold", body, idempotency_key)


@router.post("/journeys/{journey_id}/resume")
def resume(
    journey_id: int,
    body: VersionIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(rules.MOVES["resume"].permission),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return _move(db, actor, journey_id, "resume", body, idempotency_key)


@router.post("/journeys/{journey_id}/complete")
def complete(
    journey_id: int,
    body: CloseIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(rules.MOVES["complete"].permission),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return _move(db, actor, journey_id, "complete", body, idempotency_key)


@router.post("/journeys/{journey_id}/discontinue")
def discontinue(
    journey_id: int,
    body: CloseIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(rules.MOVES["discontinue"].permission),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return _move(db, actor, journey_id, "discontinue", body, idempotency_key)


@router.post("/journeys/{journey_id}/reopen")
def reopen(
    journey_id: int,
    body: ReopenIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(rules.MOVES["reopen"].permission),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return _move(db, actor, journey_id, "reopen", body, idempotency_key)


@router.post("/journeys/{journey_id}/notes", status_code=201)
def add_note(
    journey_id: int,
    body: NoteIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(NOTES_CREATE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, f"POST /journeys/{journey_id}/notes", body.model_dump(mode="json"),
        lambda: service.add_note(db, actor, journey_id, body),
    )  # fmt: skip


# --- Sessions (F-10-T3; PRD #62 req. 7, 8; each rule is the permission ``rules.SESSION_MOVES`` names) --


def _session_rule(action: str) -> str:
    permission = rules.SESSION_MOVES[action].permission
    assert permission is not None, action
    return permission


@router.post("/journeys/{journey_id}/sessions/{session_id}/complete")
def complete_session(
    journey_id: int,
    session_id: int,
    body: VersionIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(_session_rule("complete")),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, f"POST /journeys/{journey_id}/sessions/{session_id}/complete",
        body.model_dump(mode="json"), lambda: sessions.complete(db, actor, journey_id, session_id, body),
        status_code=200,
    )  # fmt: skip


@router.post("/journeys/{journey_id}/sessions", status_code=201)
def record_session(
    journey_id: int,
    body: RecordSessionIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(_session_rule("record")),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, f"POST /journeys/{journey_id}/sessions", body.model_dump(mode="json"),
        lambda: sessions.record(db, actor, journey_id, body),
    )  # fmt: skip


@router.post("/journeys/{journey_id}/sessions/{session_id}/undo")
def undo_session(
    journey_id: int,
    session_id: int,
    body: UndoSessionIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(_session_rule("undo")),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, f"POST /journeys/{journey_id}/sessions/{session_id}/undo",
        body.model_dump(mode="json"), lambda: sessions.undo(db, actor, journey_id, session_id, body),
        status_code=200,
    )  # fmt: skip
