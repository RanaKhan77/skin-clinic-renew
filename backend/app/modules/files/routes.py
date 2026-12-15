"""File endpoints (F-01-T06). Uploading needs files.upload; opening needs files.view and returns a
short-lived link. The content route has no sign-in header (images load through <img src>), so the
signed, expiring token in the address is its access check.
"""

from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.permissions import public, require
from app.core.request_context import Actor
from app.modules.files import service
from app.modules.files.storage import FileStorage, get_storage

router = APIRouter(prefix="/files", tags=["files"])
API_PREFIX = "/api/v1"


class FileOut(BaseModel):
    id: int
    category: str
    content_type: str
    size_bytes: int
    original_name: str | None
    has_viewing_copy: bool


class LinkOut(BaseModel):
    url: str
    expires_in: int


@router.post("", status_code=201, response_model=FileOut)
async def upload(
    file: UploadFile = File(...),
    category: str = Form(...),
    actor: Actor = require("files.upload"),
    db: Session = Depends(get_db),
    storage: FileStorage = Depends(get_storage),
) -> FileOut:
    data = await file.read()
    row = service.save_upload(
        db, storage, actor, data=data, original_name=file.filename, category=category,
        branch_id=actor.active_branch_id,
    )  # fmt: skip
    db.commit()
    return FileOut(
        id=row.id, category=row.category, content_type=row.content_type, size_bytes=row.size_bytes,
        original_name=row.original_name, has_viewing_copy=row.preview_key is not None,
    )  # fmt: skip


@router.get("/{file_id}/link", response_model=LinkOut)
def link(
    file_id: int,
    variant: Literal["view", "original"] = "view",
    actor: Actor = require("files.view"),
    db: Session = Depends(get_db),
) -> LinkOut:
    result = service.issue_link(db, actor, file_id, variant=variant, api_prefix=API_PREFIX)
    return LinkOut(url=result.url, expires_in=result.expires_in)


@router.get("/content/{token}", dependencies=[public()])
def content(
    token: str, db: Session = Depends(get_db), storage: FileStorage = Depends(get_storage)
) -> Response:
    row, data, content_type = service.read_by_link(db, storage, token)
    return Response(
        data,
        media_type=content_type,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": "inline",
        },
    )
