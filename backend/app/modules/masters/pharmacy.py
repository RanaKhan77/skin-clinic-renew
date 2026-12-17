"""Medicine rules (F-04-T2; PRD #25 req. 7; tech spec #25 §Architecture req. 7; Appendix A.1 9.13.10).

- A medicine created without an item code takes the next number of F-03's organisation-wide
  ``item_code`` series; a number already typed by hand (without regard to case) is skipped.
- A scheduled medicine (H, H1 or X) is sold on prescription: on create it defaults to
  "prescription required", and it cannot be saved without it.
"""

from collections.abc import Mapping
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict
from app.core.request_context import Actor
from app.modules.masters.framework import FieldError
from app.modules.masters.models.pharmacy import Medicine
from app.modules.settings.numbering import next_number

ITEM_CODE_SERIES = "item_code"
# A technical guard against an endless loop, not a business value: each attempt skips a number
# that was typed by hand.
_MAX_SKIPS = 1000
SCHEDULED = ("H", "H1", "X")


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _code_taken(db: Session, organisation_id: int, code: str) -> bool:
    query = select(Medicine.id).where(
        Medicine.organisation_id == organisation_id, func.lower(Medicine.item_code) == code.lower()
    )
    return db.scalar(query.limit(1)) is not None


def next_item_code(db: Session, organisation_id: int) -> str:
    """The next ``item_code`` number not already used by a medicine of the organisation. Taken in
    the caller's transaction, before the medicine row is added (``next_number`` flushes)."""
    limit: int | None = getattr(Medicine.__table__.c.item_code.type, "length", None)
    for _ in range(_MAX_SKIPS):
        code = next_number(db, organisation_id=organisation_id, branch_id=None, key=ITEM_CODE_SERIES)
        if limit is not None and len(code) > limit:
            # The series format (F-03 Number series) makes codes the field cannot hold.
            raise AppError(
                f"The item code format makes codes longer than {limit} characters. "
                "Shorten it in Number series, or enter the item code.",
                code="item_code_too_long",
                field="item_code",
                status_code=422,
            )
        if not _code_taken(db, organisation_id, code):
            return code
    raise Conflict(
        "Every nearby item code is already in use. Enter the item code.", code="item_code_exhausted"
    )


def prepare_medicine(db: Session, actor: Actor, data: dict[str, Any]) -> None:
    """Fill the derived values of a new medicine: its item code and, for a scheduled medicine, the
    prescription flag when it was not sent."""
    if _blank(data.get("item_code")):
        data["item_code"] = next_item_code(db, actor.organisation_id)
    if data.get("schedule") in SCHEDULED and data.get("prescription_required") is None:
        data["prescription_required"] = True


def check_medicine(row: Mapping[str, Any]) -> FieldError | None:
    if row.get("schedule") in SCHEDULED and row.get("prescription_required") is False:
        return FieldError(
            "prescription_required",
            "prescription_required",
            "A scheduled medicine (H, H1 or X) is sold on prescription only.",
        )
    return None
