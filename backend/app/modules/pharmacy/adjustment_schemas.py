"""Request bodies of the stock adjustment routes (F-14-T4). Unknown fields are refused; free text goes
through ``PlainText`` (control characters refused)."""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.base import Quantity
from app.modules.patients.schemas import PlainText
from app.modules.pharmacy import rules


class AdjustmentIn(BaseModel):
    """Add or remove stock on one batch: the quantity is positive and the direction says which way."""

    model_config = ConfigDict(extra="forbid")

    batch_id: int
    direction: Literal["in", "out"]
    quantity: Decimal = Field(gt=0, max_digits=Quantity.precision, decimal_places=Quantity.scale)
    reason_id: int
    note: PlainText | None = Field(default=None, max_length=rules.NOTE_LEN)
    version: int
