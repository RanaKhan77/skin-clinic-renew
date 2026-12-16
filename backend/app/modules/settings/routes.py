"""Admin › Settings API (F-03-T01; REQ-SET-001 to REQ-SET-003; tech spec #19 Contracts).

Reads need ``admin.settings.view``. A change also needs the setting's own permission (or
``admin.settings.manage``), checked in the service, so a user with only ``admin.settings.billing``
cannot change a Security setting by calling the API directly (inv#3). Changes send the ``version``
they loaded (inv#11); a repeated first value changes nothing. A setting set by the server
installation (read without an organisation) is listed read-only and a change or reset of it answers
409 ``setting_installation_only`` (Product Owner decision 7760574233).

Number series (F-03-T03): listed with ``admin.settings.view``, changed with
``admin.settings.manage``; a series of another organisation or a branch the user cannot see answers
404 (inv#2).

Print header (F-03-T04): the resolved header of a branch, with ``admin.settings.view``; a branch of
another organisation or one the user cannot see answers 404 (inv#2).
"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.permissions import require
from app.core.request_context import Actor
from app.modules.settings import numbering, printing, service
from app.modules.settings.schemas import (
    AreaOut,
    NumberSeriesChange,
    NumberSeriesOut,
    PrintHeaderOut,
    SettingChange,
    SettingOut,
    SettingReset,
)
from app.modules.settings.service import Target

router = APIRouter(prefix="/admin", tags=["admin"])

VIEW = "admin.settings.view"
MANAGE = "admin.settings.manage"


@router.get("/settings/areas", response_model=list[AreaOut])
def list_areas(actor: Actor = require(VIEW)) -> list[dict[str, object]]:
    return service.list_areas(actor)


@router.get("/settings", response_model=list[SettingOut])
def list_settings(
    area: str | None = None,
    branch_id: int | None = None,
    role_id: int | None = None,
    user_id: int | None = None,
    actor: Actor = require(VIEW),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    target = Target(branch_id=branch_id, role_id=role_id, user_id=user_id)
    return service.list_settings(db, actor, area=area, target=target)


@router.put("/settings/{key}", response_model=SettingOut)
def change_setting(
    key: str, body: SettingChange, actor: Actor = require(VIEW), db: Session = Depends(get_db)
) -> dict[str, object]:
    target = Target(branch_id=body.branch_id, role_id=body.role_id, user_id=body.user_id)
    service.set_setting(db, actor, key, value=body.value, version=body.version, target=target)
    db.commit()
    return service.setting_entry(db, actor, key, target)


@router.post("/settings/{key}/reset", response_model=SettingOut)
def reset_setting(
    key: str, body: SettingReset, actor: Actor = require(VIEW), db: Session = Depends(get_db)
) -> dict[str, object]:
    target = Target(branch_id=body.branch_id, role_id=body.role_id, user_id=body.user_id)
    service.reset_setting(db, actor, key, version=body.version, target=target)
    db.commit()
    return service.setting_entry(db, actor, key, target)


@router.get("/number-series", response_model=list[NumberSeriesOut])
def list_number_series(
    actor: Actor = require(VIEW), db: Session = Depends(get_db)
) -> list[dict[str, object]]:
    return numbering.list_series(db, actor)


@router.put("/number-series", response_model=NumberSeriesOut)
def change_number_series(
    body: NumberSeriesChange, actor: Actor = require(MANAGE), db: Session = Depends(get_db)
) -> dict[str, object]:
    entry = numbering.update_series(
        db,
        actor,
        branch_id=body.branch_id,
        key=body.key,
        pattern=body.pattern,
        padding=body.padding,
        reset_rule=body.reset_rule,
        next_number=body.next_number,
        version=body.version,
    )
    db.commit()
    return entry


@router.get("/print/header", response_model=PrintHeaderOut)
def get_print_header(
    branch_id: int, actor: Actor = require(VIEW), db: Session = Depends(get_db)
) -> printing.PrintHeader:
    return printing.header_for(db, actor, branch_id)
