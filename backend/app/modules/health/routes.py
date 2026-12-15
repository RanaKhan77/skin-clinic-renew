"""Health endpoint for monitoring (TR-BE-20)."""

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.permissions import public
from app.modules.files.storage import get_storage

router = APIRouter(tags=["health"])


@router.get("/health", dependencies=[public()])
def health(db: Session = Depends(get_db)) -> JSONResponse:
    checks: dict[str, str] = {}
    try:
        db.execute(text("select 1"))
        checks["database"] = "ok"
    except Exception:  # noqa: BLE001 - any failure means the database is down
        checks["database"] = "down"
    checks["storage"] = "ok" if get_storage().healthy() else "down"
    ok = all(v == "ok" for v in checks.values())
    return JSONResponse(
        {"status": "ok" if ok else "degraded", "checks": checks}, status_code=200 if ok else 503
    )
