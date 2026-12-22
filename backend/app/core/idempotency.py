"""Repeated submissions (REQ-NFR-006, TR-BE-12).

Create and payment endpoints take an ``Idempotency-Key`` header. The first request runs and its
response is stored; a repeat with the same key returns the stored response instead of creating a
second record. The same key with a different body is refused. A ``Decimal`` in the answer is stored
and returned as its exact decimal string (F-11). ``action`` must not commit:
the stored response and the
created record are committed together.

Usage in a route::

    return run_once(db, actor, key, "POST /patients", body.model_dump(mode="json"),
                    lambda: service.create_patient(db, actor, body))
"""

import hashlib
import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict
from app.core.request_context import Actor
from app.modules.auth.models import IdempotencyRequest
from app.modules.settings.service import get_setting

HEADER = "Idempotency-Key"
DECIMAL_AS_TEXT: dict[Any, Callable[[Any], Any]] = {Decimal: lambda value: format(value, "f")}


def _hash(payload: Any) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def run_once(
    db: Session,
    actor: Actor,
    key: str | None,
    endpoint: str,
    payload: Any,
    action: Callable[[], Any],
    *,
    status_code: int | Callable[[], int] = 201,
) -> JSONResponse:
    """``status_code`` may be a callable read after ``action`` ran, for an action whose answer
    depends on what it found (an arrival that only returns the stored visit answers 200)."""
    if not key or not (8 <= len(key) <= 80):
        raise AppError(
            "A request id is required for this action.", code="idempotency_key_required", field=HEADER
        )
    assert actor.user_id is not None
    request_hash = _hash(payload)
    now = datetime.now(UTC)
    existing = db.scalar(
        select(IdempotencyRequest).where(
            IdempotencyRequest.user_id == actor.user_id,
            IdempotencyRequest.request_key == key,
            IdempotencyRequest.expires_at > now,
        )
    )
    if existing is not None:
        if existing.endpoint != endpoint or existing.request_hash != request_hash:
            raise Conflict(
                "This request id was already used for a different request.", code="idempotency_key_reused"
            )
        return JSONResponse(
            existing.response_body,
            status_code=existing.response_status,
            headers={"Idempotent-Replay": "true"},
        )

    # A Decimal is stored and answered as its exact decimal string, never a JSON float (inv#10;
    # tech spec #95 Open architecture decision 13).
    body = jsonable_encoder(action(), custom_encoder=DECIMAL_AS_TEXT)
    status = status_code() if callable(status_code) else status_code
    hours = int(get_setting("security.idempotency_hours", organisation_id=actor.organisation_id, db=db))
    db.add(
        IdempotencyRequest(
            organisation_id=actor.organisation_id,
            user_id=actor.user_id,
            request_key=key,
            endpoint=endpoint,
            request_hash=request_hash,
            response_status=status,
            response_body=body,
            expires_at=now + timedelta(hours=hours),
        )
    )
    try:
        db.commit()
    except IntegrityError:
        # A parallel duplicate committed first: undo this one and replay the stored answer.
        db.rollback()
        stored = db.scalar(
            select(IdempotencyRequest).where(
                IdempotencyRequest.user_id == actor.user_id, IdempotencyRequest.request_key == key
            )
        )
        if stored is None:
            raise
        return JSONResponse(
            stored.response_body, status_code=stored.response_status, headers={"Idempotent-Replay": "true"}
        )
    return JSONResponse(body, status_code=status)
