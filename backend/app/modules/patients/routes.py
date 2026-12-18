"""Patients API: search, the duplicate check and the read side (F-06-T1); registration, edit, opening
a visit, the charges preview and the OP slip (F-06-T2); closing a duplicate and reopening it
(F-06-T3) (tech spec #44 §Contracts, routes).

Every route declares one access rule (inv#3): ``patients.view`` to search and read (OP slips
included), ``patients.manage`` to register, edit, open visits, preview charges and run the
duplicate check, ``patients.close_duplicate`` to close a duplicate and reopen it. Creates take an
``Idempotency-Key`` (inv#11); edits, closes and reopens a ``version``. A patient, visit or document
of another organisation, branch or an outside location answers 404 (inv#2). Search text
and the duplicate-check values travel in POST bodies, never in URLs, so names and mobiles do not
reach the access logs.
"""

from typing import Any

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.idempotency import HEADER, run_once
from app.core.permissions import require
from app.core.request_context import Actor
from app.modules.patients import service
from app.modules.patients.schemas import (
    MAX_PAGE,
    ChargesIn,
    CloseIn,
    DuplicatesIn,
    PatientEditIn,
    RegisterIn,
    ReopenIn,
    SearchIn,
    VisitIn,
)

router = APIRouter(tags=["patients"])
API_PREFIX = "/api/v1"
VIEW = "patients.view"
MANAGE = "patients.manage"
CLOSE = "patients.close_duplicate"


class LinkOut(BaseModel):
    url: str
    expires_in: int


@router.get("/reception/options")
def registration_options(actor: Actor = require(VIEW), db: Session = Depends(get_db)) -> dict[str, Any]:
    return service.options(db, actor)


@router.post("/patients/search")
def search(body: SearchIn, actor: Actor = require(VIEW), db: Session = Depends(get_db)) -> dict[str, Any]:
    return service.search(db, actor, q=body.q, filter=body.filter, page=body.page)


@router.post("/patients/duplicates")
def duplicates(
    body: DuplicatesIn, actor: Actor = require(MANAGE), db: Session = Depends(get_db)
) -> dict[str, Any]:
    born, estimated = service.birth_from_input(db, actor, date_of_birth=body.date_of_birth, age=body.age)
    items = service.find_possible_duplicates(
        db, actor, mobile=body.mobile, full_name=body.full_name, date_of_birth=born,
        dob_is_estimated=estimated, exclude_id=body.exclude_patient_id,
    )  # fmt: skip
    return {"items": items}


@router.get("/patients/{patient_id}")
def details(patient_id: int, actor: Actor = require(VIEW), db: Session = Depends(get_db)) -> dict[str, Any]:
    return service.details(db, actor, patient_id)


@router.get("/patients/{patient_id}/visits")
def visits(
    patient_id: int,
    page: int = Query(default=1, ge=1, le=MAX_PAGE),
    actor: Actor = require(VIEW),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return service.visits(db, actor, patient_id, page=page)


@router.get("/patients/{patient_id}/documents/{document_id}/link", response_model=LinkOut)
def document_link(
    patient_id: int, document_id: int, actor: Actor = require(VIEW), db: Session = Depends(get_db)
) -> LinkOut:
    link = service.document_link(db, actor, patient_id, document_id, api_prefix=API_PREFIX)
    return LinkOut(url=link.url, expires_in=link.expires_in)


@router.post("/patients", status_code=201)
def register(
    body: RegisterIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(MANAGE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, "POST /patients", body.model_dump(mode="json"),
        lambda: service.register(db, actor, body),
    )  # fmt: skip


@router.patch("/patients/{patient_id}")
def edit(
    patient_id: int, body: PatientEditIn, actor: Actor = require(MANAGE), db: Session = Depends(get_db)
) -> dict[str, Any]:
    result = service.edit(db, actor, patient_id, body)
    db.commit()
    return result


@router.post("/patients/{patient_id}/visits", status_code=201)
def open_visit(
    patient_id: int,
    body: VisitIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(MANAGE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, f"POST /patients/{patient_id}/visits", body.model_dump(mode="json"),
        lambda: service.open_visit(db, actor, patient_id, body),
    )  # fmt: skip


@router.post("/visits/charges")
def charges_preview(
    body: ChargesIn, actor: Actor = require(MANAGE), db: Session = Depends(get_db)
) -> dict[str, Any]:
    return service.charges_preview(db, actor, body)


@router.get("/visits/{visit_id}/slip")
def slip(visit_id: int, actor: Actor = require(VIEW), db: Session = Depends(get_db)) -> dict[str, Any]:
    return service.slip(db, actor, visit_id)


@router.post("/patients/{patient_id}/close")
def close(
    patient_id: int, body: CloseIn, actor: Actor = require(CLOSE), db: Session = Depends(get_db)
) -> dict[str, Any]:
    result = service.close(db, actor, patient_id, body)
    db.commit()
    return result


@router.post("/patients/{patient_id}/reopen")
def reopen(
    patient_id: int, body: ReopenIn, actor: Actor = require(CLOSE), db: Session = Depends(get_db)
) -> dict[str, Any]:
    result = service.reopen(db, actor, patient_id, body)
    db.commit()
    return result
