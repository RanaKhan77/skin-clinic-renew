"""Admin › Migration › Master review API (F-05-T4; PRD #36 req. 10 to 12; tech spec #36 §Contracts, API).

Reads need ``migration.view``; value-map changes and the sign-off need ``migration.manage`` (inv#3).
There is no route that starts a run: a run is the ``migrate`` command (administrator only). The sign-off
takes an ``Idempotency-Key``; a value-map change sends the ``version`` it loaded (inv#11).
"""

from typing import Any

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.idempotency import HEADER, run_once
from app.core.permissions import require
from app.core.request_context import Actor
from app.modules.migration import review

router = APIRouter(prefix="/admin/migration", tags=["admin"])

VIEW = "migration.view"
MANAGE = "migration.manage"
MAX_ID = 2**63 - 1  # the database's integer range


class ValueMapChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_id: int | None = Field(default=None, ge=1, le=MAX_ID)
    not_a_value: bool | None = None
    version: int | None = None


class SignOff(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: int = Field(ge=1, le=MAX_ID)
    review_version: str | None = Field(default=None, max_length=64)


@router.get("/runs")
def list_runs(actor: Actor = require(VIEW), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    return review.list_runs(db, actor)


@router.get("/runs/{run_id}")
def get_run(run_id: int, actor: Actor = require(VIEW), db: Session = Depends(get_db)) -> dict[str, Any]:
    return review.get_run(db, actor, run_id)


@router.get("/review")
def get_review(actor: Actor = require(VIEW), db: Session = Depends(get_db)) -> dict[str, Any]:
    return review.build_review(db, actor)


@router.get("/value-maps")
def list_value_maps(
    kind: str = Query(max_length=30), actor: Actor = require(VIEW), db: Session = Depends(get_db)
) -> dict[str, Any]:
    return review.list_value_maps(db, actor, kind)


@router.patch("/value-maps/{entry_id}")
def change_value_map(
    entry_id: int, body: ValueMapChange, actor: Actor = require(MANAGE), db: Session = Depends(get_db)
) -> dict[str, Any]:
    result = review.change_value_map(
        db, actor, entry_id, target_id=body.target_id, not_a_value=body.not_a_value, version=body.version
    )
    db.commit()
    return result


@router.post("/review/sign-off")
def sign_off(
    body: SignOff,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(MANAGE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db,
        actor,
        idempotency_key,
        "POST /admin/migration/review/sign-off",
        body.model_dump(mode="json"),
        lambda: review.sign_off(db, actor, body.run_id, body.review_version),
    )
