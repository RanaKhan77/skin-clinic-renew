"""Request shapes of the purchase return routes (F-14-T3; tech spec #86 §Contracts, return routes).

Presence, ranges and decimal places are checked by the service, so the refusal names the field with
its code. The reason is free text that refuses control characters (``PlainText``) and is never
repeated in an error (inv#21). The quantity arrives as a decimal string (or number) and stays exact.
"""

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.core.ids import MAX_ID, MIN_ID
from app.modules.patients.schemas import PlainText
from app.modules.pharmacy import rules


class ReturnIn(BaseModel):
    """Return a quantity of an invoice line's batch to its supplier, from the copy of the batch's
    ``version`` the user saw."""

    model_config = ConfigDict(extra="forbid")

    invoice_line_id: int | None = Field(default=None, ge=MIN_ID, le=MAX_ID)
    quantity: Decimal | None = None
    reason: PlainText | None = Field(default=None, max_length=rules.RETURN_REASON_LEN)
    batch_version: int | None = None
