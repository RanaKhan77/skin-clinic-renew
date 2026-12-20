"""Consultations API of F-09-T1 and T2 (tech spec #78 §Contracts, routes): start, the consultation's
header, journey links, a journey started from the consultation and the inline diagnosis keyword;
F-09-T2's whole-draft save, the form's options and the medicine search; F-09-T4's submit and reopen
(``lifecycle``); F-09-T5's reads: the doctor queue, one version, the case sheet print data, the patient's
earlier consultations and a journey's consultations. F-09-T3's notes routes are on ``notes.notes_router``.

Every route declares one access rule (inv#3): the reads need ``consultations.view``, the writes
``consultations.write`` (the own rule and, to start a journey, ``journeys.create`` are checked by the
service); a reopen needs ``consultations.amend`` or ``consultations.amend_all`` (the author rule is the
service's). Each write takes an ``Idempotency-Key``; a change to the consultation carries its ``version``
(inv#11). There is no delete route (inv#5).
"""

from typing import Any

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.idempotency import HEADER, run_once
from app.core.ids import MAX_ID, MIN_ID
from app.core.permissions import require, require_any
from app.core.request_context import Actor
from app.modules.consultations import lifecycle, reads, service
from app.modules.consultations.schemas import (
    KeywordIn,
    LinkIn,
    MedicineSearchIn,
    ReopenIn,
    SaveIn,
    StartIn,
    StartJourneyIn,
    VersionIn,
)

router = APIRouter(tags=["consultations"])
VIEW = "consultations.view"
WRITE = "consultations.write"
AMEND = "consultations.amend"
AMEND_ALL = "consultations.amend_all"


def _created(found: dict[str, Any]) -> int:
    return 201 if found.get("created") else 200


# --- Fixed paths first --------------------------------------------------------------------------------


@router.post("/consultations", status_code=201)
def start(
    body: StartIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(WRITE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    found: dict[str, Any] = {}

    def action() -> dict[str, Any]:
        found.update(service.start(db, actor, body))
        return found

    return run_once(
        db, actor, idempotency_key, "POST /consultations", body.model_dump(mode="json"), action,
        status_code=lambda: _created(found),
    )  # fmt: skip


@router.post("/consultations/diagnosis-keywords", status_code=201)
def add_keyword(
    body: KeywordIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(WRITE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    found: dict[str, Any] = {}

    def action() -> dict[str, Any]:
        found.update(service.add_keyword(db, actor, body))
        return found

    return run_once(
        db, actor, idempotency_key, "POST /consultations/diagnosis-keywords", body.model_dump(mode="json"),
        action, status_code=lambda: _created(found),
    )  # fmt: skip


@router.get("/consultations/options")
def options(actor: Actor = require(VIEW), db: Session = Depends(get_db)) -> dict[str, Any]:
    return reads.options(db, actor)


@router.post("/consultations/medicines/search")
def search_medicines(
    body: MedicineSearchIn, actor: Actor = require(WRITE), db: Session = Depends(get_db)
) -> dict[str, Any]:
    return reads.search_medicines(db, actor, body.q)


@router.get("/consultations/queue")
def queue(actor: Actor = require(WRITE), db: Session = Depends(get_db)) -> dict[str, Any]:
    return reads.queue(db, actor)


@router.get("/patients/{patient_id}/consultations")
def patient_consultations(
    patient_id: int,
    journey_id: int | None = Query(default=None, ge=MIN_ID, le=MAX_ID),
    page: int = Query(default=1, ge=1, le=1000),
    actor: Actor = require(VIEW),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return reads.patient_consultations(db, actor, patient_id, journey_id=journey_id, page=page)


@router.get("/journeys/{journey_id}/consultations")
def journey_consultations(
    journey_id: int, actor: Actor = require(VIEW), db: Session = Depends(get_db)
) -> dict[str, Any]:
    return reads.journey_consultations(db, actor, journey_id)


# --- One consultation -------------------------------------------------------------------------------


@router.get("/consultations/{consultation_id}")
def detail(
    consultation_id: int, actor: Actor = require(VIEW), db: Session = Depends(get_db)
) -> dict[str, Any]:
    return reads.consultation(db, actor, consultation_id)


@router.get("/consultations/{consultation_id}/versions/{number}")
def version(
    consultation_id: int, number: int, actor: Actor = require(VIEW), db: Session = Depends(get_db)
) -> dict[str, Any]:
    return reads.version(db, actor, consultation_id, number)


@router.get("/consultations/{consultation_id}/print")
def print_data(
    consultation_id: int,
    version: int | None = Query(default=None, ge=1, le=MAX_ID),
    actor: Actor = require(VIEW),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return reads.case_sheet(db, actor, consultation_id, version)


@router.put("/consultations/{consultation_id}")
def save(
    consultation_id: int,
    body: SaveIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(WRITE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, f"PUT /consultations/{consultation_id}", body.model_dump(mode="json"),
        lambda: service.save(db, actor, consultation_id, body), status_code=200,
    )  # fmt: skip


@router.post("/consultations/{consultation_id}/journeys", status_code=201)
def link(
    consultation_id: int,
    body: LinkIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(WRITE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, f"POST /consultations/{consultation_id}/journeys",
        body.model_dump(mode="json"), lambda: service.link(db, actor, consultation_id, body),
    )  # fmt: skip


@router.post("/consultations/{consultation_id}/journeys/start", status_code=201)
def start_journey(
    consultation_id: int,
    body: StartJourneyIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(WRITE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, f"POST /consultations/{consultation_id}/journeys/start",
        body.model_dump(mode="json"), lambda: service.start_journey(db, actor, consultation_id, body),
    )  # fmt: skip


@router.post("/consultations/{consultation_id}/journeys/{journey_id}/unlink")
def unlink(
    consultation_id: int,
    journey_id: int,
    body: VersionIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(WRITE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, f"POST /consultations/{consultation_id}/journeys/{journey_id}/unlink",
        body.model_dump(mode="json"), lambda: service.unlink(db, actor, consultation_id, journey_id, body),
        status_code=200,
    )  # fmt: skip


@router.post("/consultations/{consultation_id}/submit", status_code=201)
def submit(
    consultation_id: int,
    body: VersionIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(WRITE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, f"POST /consultations/{consultation_id}/submit",
        body.model_dump(mode="json"), lambda: lifecycle.submit(db, actor, consultation_id, body),
    )  # fmt: skip


@router.post("/consultations/{consultation_id}/reopen")
def reopen(
    consultation_id: int,
    body: ReopenIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require_any(AMEND, AMEND_ALL),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, f"POST /consultations/{consultation_id}/reopen",
        body.model_dump(mode="json"), lambda: lifecycle.reopen(db, actor, consultation_id, body),
        status_code=200,
    )  # fmt: skip
