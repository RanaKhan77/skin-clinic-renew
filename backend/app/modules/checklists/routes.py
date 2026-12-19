"""Checklists API (F-07-T1; tech spec #70 §Contracts, routes; Settings › Checklists).

Every route declares one access rule (inv#3): the reads accept ``checklists.manage`` or
``admin.settings.view`` (the manager sees the screen read-only, as Settings); the writes need
``checklists.manage``. Creating a template and saving the current version take an ``Idempotency-Key``;
a rename carries the template's ``version`` and a save the version's counter (inv#11). There is no
delete route (inv#5): a question or option is deactivated in a save.
"""

from typing import Any

from fastapi import APIRouter, Depends, Header
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.idempotency import HEADER, run_once
from app.core.permissions import require, require_any
from app.core.request_context import Actor
from app.modules.checklists import service
from app.modules.checklists.schemas import CreateIn, RenameIn, SaveIn

router = APIRouter(tags=["checklists"])
MANAGE = "checklists.manage"
SETTINGS_VIEW = "admin.settings.view"


@router.get("/checklists")
def list_templates(
    actor: Actor = require_any(MANAGE, SETTINGS_VIEW), db: Session = Depends(get_db)
) -> dict[str, Any]:
    return service.list_templates(db, actor)


@router.get("/checklists/{template_id}")
def detail(
    template_id: int, actor: Actor = require_any(MANAGE, SETTINGS_VIEW), db: Session = Depends(get_db)
) -> dict[str, Any]:
    return service.detail(db, actor, template_id)


@router.get("/checklists/{template_id}/versions/{number}")
def past_version(
    template_id: int,
    number: int,
    actor: Actor = require_any(MANAGE, SETTINGS_VIEW),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return service.past_version(db, actor, template_id, number)


@router.post("/checklists", status_code=201)
def create(
    body: CreateIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(MANAGE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, "POST /checklists", body.model_dump(mode="json"),
        lambda: service.create(db, actor, body),
    )  # fmt: skip


@router.patch("/checklists/{template_id}")
def rename(
    template_id: int, body: RenameIn, actor: Actor = require(MANAGE), db: Session = Depends(get_db)
) -> dict[str, Any]:
    result = service.rename(db, actor, template_id, body)
    db.commit()
    return result


@router.put("/checklists/{template_id}/versions/current")
def save_current(
    template_id: int,
    body: SaveIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(MANAGE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, f"PUT /checklists/{template_id}/versions/current",
        body.model_dump(mode="json"), lambda: service.save_current(db, actor, template_id, body),
        status_code=200,
    )  # fmt: skip
