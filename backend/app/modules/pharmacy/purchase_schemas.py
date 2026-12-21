"""Request shapes of the supplier invoice routes (F-14-T2; tech spec #86 §Contracts, purchase routes).

Presence, ranges, decimal places, active masters and the line cap are checked by the service, so the
refusal names the field (``lines[i].quantity``) with its code. Free text refuses control characters
(``PlainText``) and is never repeated in an error (inv#21). Amounts arrive as decimal strings (or
numbers) and are kept as exact decimals.
"""

from datetime import date
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.ids import MAX_ID, MIN_ID
from app.modules.patients.schemas import PlainText
from app.modules.pharmacy import rules

# A bound on a list in one request against oversized bodies; the business cap (200 lines) is the
# service's, refused with ``too_many``.
_LIST_BOUND = 1000


def _id() -> Any:
    """An id in the bigint range (F-04 Verify R5)."""
    return Field(default=None, ge=MIN_ID, le=MAX_ID)


class PurchaseLineIn(BaseModel):
    """One invoice line: item, batch, expiry, quantities in the sale unit, rate (PTR), MRP and the
    discount percent. The GST rate is the item's, never sent."""

    model_config = ConfigDict(extra="forbid")

    medicine_id: int | None = _id()
    batch_number: PlainText | None = Field(default=None, max_length=rules.BATCH_NUMBER_LEN)
    expiry: date | None = None
    quantity: Decimal | None = None
    free_quantity: Decimal | None = None
    rate: Decimal | None = None
    mrp: Decimal | None = None
    discount_pct: Decimal | None = None


class PurchaseIn(BaseModel):
    """A supplier invoice at the active clinic branch (the preview takes the same body)."""

    model_config = ConfigDict(extra="forbid")

    supplier_id: int | None = _id()
    invoice_number: PlainText | None = Field(default=None, max_length=rules.INVOICE_NUMBER_LEN)
    invoice_date: date | None = None
    delivery_number: PlainText | None = Field(default=None, max_length=rules.INVOICE_NUMBER_LEN)
    delivery_date: date | None = None
    purchase_type_id: int | None = _id()
    notes: PlainText | None = Field(default=None, max_length=rules.NOTE_LEN)
    lines: list[PurchaseLineIn] = Field(default_factory=list, max_length=_LIST_BOUND)


class PurchaseCancelIn(BaseModel):
    """Cancel a saved invoice from the copy of its ``version``, with a reason (decision 1)."""

    model_config = ConfigDict(extra="forbid")

    version: int | None = None
    reason: PlainText | None = Field(default=None, max_length=rules.NOTE_LEN)
