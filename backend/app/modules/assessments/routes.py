"""Assessments API (tech spec #70 §Contracts, routes): the writes (F-07-T2) and the reads (F-07-T4:
the form's options, the patient panel, the detail, one version, the Update pre-fill).

Every route declares one access rule (inv#3): a fill, an Update and a No change need
``assessments.fill``; the reads need ``assessments.view``, the pre-fill ``assessments.fill`` (it
starts an Update); a new version of a saved assessment needs ``assessments.update`` (doctor and
administrator by default; Open architecture decision 1). Each write takes an ``Idempotency-Key``; a new
version also carries the assessment's ``version`` (inv#11). There is no delete route (inv#5).
"""

from typing import Any

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.idempotency import HEADER, run_once
from app.core.permissions import require
from app.core.request_context import Actor
from app.modules.assessments import reads, service
from app.modules.assessments.schemas import CarryForwardIn, FillIn, UpdateIn

router = APIRouter(tags=["assessments"])
VIEW = "assessments.view"
FILL = "assessments.fill"
UPDATE = "assessments.update"


# --- Reads (F-07-T4). The fixed paths come before ``/assessments/{assessment_id}``. ----------------


@router.get("/assessments/options")
def options(actor: Actor = require(VIEW), db: Session = Depends(get_db)) -> dict[str, Any]:
    return reads.options(db, actor)


@router.get("/patients/{patient_id}/assessments")
def patient_panel(
    patient_id: int,
    page: int = Query(default=1, ge=1, le=1000),
    actor: Actor = require(VIEW),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return reads.panel(db, actor, patient_id, page)


@router.get("/assessments/{assessment_id}")
def detail(assessment_id: int, actor: Actor = require(VIEW), db: Session = Depends(get_db)) -> dict[str, Any]:
    return reads.detail(db, actor, assessment_id)


@router.get("/assessments/{assessment_id}/versions/{number}")
def version(
    assessment_id: int, number: int, actor: Actor = require(VIEW), db: Session = Depends(get_db)
) -> dict[str, Any]:
    return reads.version(db, actor, assessment_id, number)


@router.get("/assessments/{assessment_id}/prefill")
def prefill(
    assessment_id: int, actor: Actor = require(FILL), db: Session = Depends(get_db)
) -> dict[str, Any]:
    return reads.prefill(db, actor, assessment_id)


# --- Writes (F-07-T2) ------------------------------------------------------------------------------


@router.post("/assessments", status_code=201)
def fill(
    body: FillIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(FILL),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, "POST /assessments", body.model_dump(mode="json"),
        lambda: service.fill(db, actor, body),
    )  # fmt: skip


@router.post("/assessments/carry-forward", status_code=201)
def carry_forward(
    body: CarryForwardIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(FILL),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, "POST /assessments/carry-forward", body.model_dump(mode="json"),
        lambda: service.carry_forward(db, actor, body),
    )  # fmt: skip


@router.post("/assessments/{assessment_id}/versions", status_code=201)
def add_version(
    assessment_id: int,
    body: UpdateIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(UPDATE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, f"POST /assessments/{assessment_id}/versions",
        body.model_dump(mode="json"), lambda: service.add_version(db, actor, assessment_id, body),
    )  # fmt: skip
