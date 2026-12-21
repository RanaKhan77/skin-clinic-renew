"""Request shapes of the supplier payment routes (F-14-T3; tech spec #86 §Contracts, payment routes).

Presence, ranges, decimal places and active masters are checked by the service, so the refusal names
the field (``allocations[i].amount``) with its code. Free text refuses control characters
(``PlainText``) and is never repeated in an error (inv#21). Amounts arrive as decimal strings (or
numbers) and stay exact.
"""

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.core.ids import MAX_ID, MIN_ID
from app.modules.patients.schemas import PlainText
from app.modules.pharmacy import rules

# A bound on a list in one request against oversized bodies.
_LIST_BOUND = 1000


class AllocationIn(BaseModel):
    """The part of a payment applied to one invoice."""

    model_config = ConfigDict(extra="forbid")

    invoice_id: int | None = Field(default=None, ge=MIN_ID, le=MAX_ID)
    amount: Decimal | None = None


class PaymentIn(BaseModel):
    """A payment to a supplier at the active clinic branch, applied to none, one or more of its
    invoices; any rest stays on account."""

    model_config = ConfigDict(extra="forbid")

    supplier_id: int | None = Field(default=None, ge=MIN_ID, le=MAX_ID)
    paid_on: date | None = None
    payment_mode_id: int | None = Field(default=None, ge=MIN_ID, le=MAX_ID)
    reference: PlainText | None = Field(default=None, max_length=rules.REFERENCE_LEN)
    amount: Decimal | None = None
    notes: PlainText | None = Field(default=None, max_length=rules.NOTE_LEN)
    allocations: list[AllocationIn] = Field(default_factory=list, max_length=_LIST_BOUND)


class AllocateIn(BaseModel):
    """Apply a payment's balance on account to invoices later, from the copy of its ``version``."""

    model_config = ConfigDict(extra="forbid")

    version: int | None = None
    allocations: list[AllocationIn] = Field(default_factory=list, max_length=_LIST_BOUND)


class PaymentCancelIn(BaseModel):
    """Cancel a payment from the copy of its ``version``, with a reason."""

    model_config = ConfigDict(extra="forbid")

    version: int | None = None
    reason: PlainText | None = Field(default=None, max_length=rules.NOTE_LEN)
