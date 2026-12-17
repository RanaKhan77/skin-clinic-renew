"""Admin › Masters API (F-04-T1; PRD #25 req. 1 and 11; tech spec #25 §Contracts, API).

Every route declares ``require_any("masters.view", "masters.pharmacy.manage")`` (inv#3); the service
then checks the master's own read or write rule. There is no DELETE route: master values are
deactivated, never deleted (inv#5). Creates take an ``Idempotency-Key``; edits and status changes
send the ``version`` they loaded (inv#11).
"""

from datetime import date, time
from typing import Any

from fastapi import APIRouter, Body, Depends, File, Header, Query, UploadFile
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.idempotency import HEADER, run_once
from app.core.permissions import require_any
from app.core.request_context import Actor
from app.modules.masters import doctors, excel, service, treatments
from app.modules.masters.catalogue import PHARMACY, VIEW

router = APIRouter(prefix="/admin/masters", tags=["admin"])

MAX_PAGE = 200
# Technical guards on the size of one request, not business values.
MAX_ITEMS = 200


def _access() -> Any:
    return require_any(VIEW, PHARMACY)


class StatusChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int | None = None


class BranchesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int | None = None
    branch_ids: list[int] = Field(max_length=MAX_ITEMS)


class TimingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    weekday: int
    start_time: time
    end_time: time
    slot_minutes: int | None = None
    break_start: time | None = None
    break_end: time | None = None
    valid_from: date | None = None
    valid_to: date | None = None


class ScheduleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int | None = None
    rows: list[TimingIn] = Field(max_length=MAX_ITEMS)


class UserLinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int | None = None
    user_id: int | None = None


class RateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: str | int
    effective_from: date


class RequirementIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int | None = None
    label: str | None = None
    detail_type: str | None = None
    required: bool = False
    sort_order: int | None = None


class RequirementsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int | None = None
    items: list[RequirementIn] = Field(max_length=MAX_ITEMS)


# --- Doctor branches, weekly timings and user link (F-04-T3); registered before the generic routes.


@router.get("/doctors/{doctor_id}/branches")
def get_doctor_branches(
    doctor_id: int, actor: Actor = _access(), db: Session = Depends(get_db)
) -> dict[str, Any]:
    return doctors.get_branches(db, actor, doctor_id)


@router.put("/doctors/{doctor_id}/branches")
def put_doctor_branches(
    doctor_id: int, body: BranchesIn, actor: Actor = _access(), db: Session = Depends(get_db)
) -> dict[str, Any]:
    result = doctors.replace_branches(db, actor, doctor_id, body.branch_ids, version=body.version)
    db.commit()
    return result


@router.get("/doctors/{doctor_id}/schedule")
def get_doctor_schedule(
    doctor_id: int, branch_id: int, actor: Actor = _access(), db: Session = Depends(get_db)
) -> dict[str, Any]:
    return doctors.get_schedule(db, actor, doctor_id, branch_id)


@router.put("/doctors/{doctor_id}/schedule")
def put_doctor_schedule(
    doctor_id: int, branch_id: int, body: ScheduleIn, actor: Actor = _access(), db: Session = Depends(get_db)
) -> dict[str, Any]:
    rows = [doctors.TimingRow(**row.model_dump()) for row in body.rows]
    result = doctors.replace_schedule(db, actor, doctor_id, branch_id, rows, version=body.version)
    db.commit()
    return result


@router.get("/doctors/{doctor_id}/user")
def get_doctor_user(
    doctor_id: int, actor: Actor = _access(), db: Session = Depends(get_db)
) -> dict[str, Any]:
    return doctors.get_user_link(db, actor, doctor_id)


@router.put("/doctors/{doctor_id}/user")
def put_doctor_user(
    doctor_id: int, body: UserLinkIn, actor: Actor = _access(), db: Session = Depends(get_db)
) -> dict[str, Any]:
    result = doctors.set_user_link(db, actor, doctor_id, body.user_id, version=body.version)
    db.commit()
    return result


# --- Treatment rates and required details (F-04-T3).


@router.get("/treatments/{treatment_id}/rates")
def get_treatment_rates(
    treatment_id: int, actor: Actor = _access(), db: Session = Depends(get_db)
) -> dict[str, Any]:
    return treatments.list_rates(db, actor, treatment_id)


@router.post("/treatments/{treatment_id}/rates", status_code=201)
def add_treatment_rate(
    treatment_id: int,
    body: RateIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = _access(),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, f"POST /admin/masters/treatments/{treatment_id}/rates",
        body.model_dump(mode="json"),
        lambda: treatments.add_rate(db, actor, treatment_id, body.amount, body.effective_from),
    )  # fmt: skip


@router.post("/treatments/{treatment_id}/rates/{rate_id}/deactivate")
def withdraw_treatment_rate(
    treatment_id: int,
    rate_id: int,
    body: StatusChange,
    actor: Actor = _access(),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    result = treatments.withdraw_rate(db, actor, treatment_id, rate_id, version=body.version)
    db.commit()
    return result


@router.get("/treatments/{treatment_id}/requirements")
def get_treatment_requirements(
    treatment_id: int, actor: Actor = _access(), db: Session = Depends(get_db)
) -> dict[str, Any]:
    return treatments.get_requirements(db, actor, treatment_id)


@router.put("/treatments/{treatment_id}/requirements")
def put_treatment_requirements(
    treatment_id: int, body: RequirementsIn, actor: Actor = _access(), db: Session = Depends(get_db)
) -> dict[str, Any]:
    items = [item.model_dump() for item in body.items]
    result = treatments.replace_requirements(db, actor, treatment_id, items, version=body.version)
    db.commit()
    return result


# --- Excel import of every master and of doctor timings (F-04-T4); before the generic routes.


@router.get("/{master}/import/template")
def import_template(master: str, actor: Actor = _access(), db: Session = Depends(get_db)) -> Response:
    content = excel.template(db, actor, master)
    disposition = f'attachment; filename="{master}-import-template.xlsx"'
    return Response(content, media_type=excel.MEDIA_TYPE, headers={"Content-Disposition": disposition})


@router.post("/{master}/import/preview")
def import_preview(
    master: str, file: UploadFile = File(...), actor: Actor = _access(), db: Session = Depends(get_db)
) -> dict[str, Any]:
    return excel.preview(db, actor, master, file.file, file.filename)


@router.post("/{master}/import/save")
def import_save(
    master: str,
    file: UploadFile = File(...),
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = _access(),
    db: Session = Depends(get_db),
) -> JSONResponse:
    importer, upload = excel.prepare(db, actor, master, file.file, file.filename)
    return run_once(
        db, actor, idempotency_key, f"POST /admin/masters/{master}/import/save",
        {"file_name": upload.name, "sha256": upload.sha256},
        lambda: excel.save(db, actor, importer, upload), status_code=200,
    )  # fmt: skip


# --- Every master (F-04-T1).


@router.get("")
def list_masters(actor: Actor = _access(), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    return service.list_masters(db, actor)


@router.get("/{master}")
def list_rows(
    master: str,
    q: str | None = Query(default=None, max_length=100),
    status: str = "all",
    limit: int = Query(default=50, ge=1, le=MAX_PAGE),
    offset: int = Query(default=0, ge=0),
    actor: Actor = _access(),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return service.list_rows(db, actor, master, q=q, status=status, limit=limit, offset=offset)


@router.post("/{master}", status_code=201)
def create_row(
    master: str,
    body: dict[str, Any] = Body(...),
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = _access(),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, f"POST /admin/masters/{master}", body,
        lambda: service.create(db, actor, master, body),
    )  # fmt: skip


@router.get("/{master}/{record_id}")
def get_row(
    master: str, record_id: int, actor: Actor = _access(), db: Session = Depends(get_db)
) -> dict[str, Any]:
    return service.get_row(db, actor, master, record_id)


@router.patch("/{master}/{record_id}")
def update_row(
    master: str,
    record_id: int,
    body: dict[str, Any] = Body(...),
    actor: Actor = _access(),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    row = service.update(db, actor, master, record_id, body)
    db.commit()
    return row


@router.post("/{master}/{record_id}/deactivate")
def deactivate_row(
    master: str, record_id: int, body: StatusChange, actor: Actor = _access(), db: Session = Depends(get_db)
) -> dict[str, Any]:
    row = service.set_active(db, actor, master, record_id, version=body.version, active=False)
    db.commit()
    return row


@router.post("/{master}/{record_id}/reactivate")
def reactivate_row(
    master: str, record_id: int, body: StatusChange, actor: Actor = _access(), db: Session = Depends(get_db)
) -> dict[str, Any]:
    row = service.set_active(db, actor, master, record_id, version=body.version, active=True)
    db.commit()
    return row
