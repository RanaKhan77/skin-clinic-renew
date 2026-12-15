"""Concurrent edits (REQ-NFR-006, TR-BE-11).

Screens send back the ``version`` they loaded. ``check_version`` refuses an outdated copy before any
change; the mapper's version column also refuses a save that races past this check (StaleDataError
-> 409 stale_record).
"""

from typing import Any

from app.core.errors import Conflict


def check_version(record: Any, expected: int | None) -> None:
    if expected is None:
        raise Conflict(
            "The record version is missing. Reload and try again.",
            code="version_required",
            status_code=422,
            field="version",
        )
    if record.version != expected:
        raise Conflict(
            "This record was changed by someone else. Reload it and try again.", code="stale_record"
        )
