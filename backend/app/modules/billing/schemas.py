"""Request shapes of the billing API (F-11-T2; tech spec #95 §Architecture, Request path, §Contracts routes).

- **Money is a decimal string** (``MoneyText``): a JSON number, an exponent, a sign or a third decimal
  place is refused 422 ``invalid_value`` naming the field, never repeating the value, so no float reaches
  the money path (inv#10, inv#21). A percent and a quantity are decimal strings too; a whole JSON number is
  also taken there, because it is exact.
- Required values and the visit, journey, master and discount rules are the service's, so its message names
  the field and the line. Free text refuses control characters. Every shape forbids unknown fields.
"""

import re
from collections.abc import Callable
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationInfo, WithJsonSchema

from app.core.errors import AppError
from app.core.ids import MAX_ID, MIN_ID
from app.modules.billing import rules
from app.modules.patients.schemas import PlainText

MONEY_PATTERN = r"[0-9]{1,10}(\.[0-9]{1,2})?"
PERCENT_PATTERN = r"[0-9]{1,3}(\.[0-9]{1,3})?"
QUANTITY_PATTERN = r"[0-9]{1,9}(\.[0-9]{1,3})?"

# A technical bound on a list in one request; the cap on a bill's lines (``rules.MAX_LINES``) is the
# service's, answered 422 ``too_many``.
_LIST_BOUND = 500

Id = int | None


def _id() -> Any:
    """An optional id in the bigint range (F-04 Verify R5)."""
    return Field(default=None, ge=MIN_ID, le=MAX_ID)


def _decimal_text(
    pattern: str, message: str, *, whole_numbers: bool
) -> Callable[[Any, ValidationInfo], Decimal]:
    """A decimal string matching ``pattern`` as a ``Decimal``; anything else is refused before pydantic
    converts it, without repeating it (inv#21)."""
    shape = re.compile(pattern)

    def check(value: Any, info: ValidationInfo) -> Decimal:
        if whole_numbers and isinstance(value, int) and not isinstance(value, bool):
            value = str(value)
        if isinstance(value, Decimal):  # a value already read (a model built in code)
            value = format(value, "f")
        if not isinstance(value, str) or shape.fullmatch(value) is None:
            raise AppError(message, code="invalid_value", status_code=422, field=info.field_name)
        return Decimal(value)

    return check


MoneyText = Annotated[
    Decimal,
    BeforeValidator(
        _decimal_text(
            MONEY_PATTERN, "Enter an amount as text with at most two decimal places.", whole_numbers=False
        )
    ),
    WithJsonSchema({"type": "string", "pattern": f"^{MONEY_PATTERN}$"}),
]
PercentText = Annotated[
    Decimal,
    BeforeValidator(
        _decimal_text(
            PERCENT_PATTERN, "Enter a percentage as text, from 0 to 100, with at most three decimal places.",
            whole_numbers=True,
        )
    ),
    WithJsonSchema({"type": "string", "pattern": f"^{PERCENT_PATTERN}$"}),
]  # fmt: skip
QuantityText = Annotated[
    Decimal,
    BeforeValidator(
        _decimal_text(
            QUANTITY_PATTERN, "Enter a quantity as text with at most three decimal places.",
            whole_numbers=True,
        )
    ),
    WithJsonSchema({"type": "string", "pattern": f"^{QUANTITY_PATTERN}$"}),
]  # fmt: skip


class _Shape(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FeeLineIn(_Shape):
    """A line of a consultation bill named by reception: the registration fee or the consultation charge.
    ``journey_id`` left out takes the appointment's journey; given empty, the line carries none."""

    item_kind: Literal["registration", "consultation"] | None = None
    journey_id: Id = _id()


class ConsultationBillIn(_Shape):
    """The consultation bill of a visit (PRD #95 req. 2). ``lines`` is needed only to bill a fee that is
    not due (a free revisit) or to choose a line's journey."""

    visit_id: Id = _id()
    payment_head_id: Id = _id()
    lines: list[FeeLineIn] | None = Field(default=None, max_length=_LIST_BOUND)


class ProcedureLineIn(_Shape):
    """A procedure line (PRD #95 req. 3, 5, 8): at most one of the three discounts. ``cess_tax_rate_id`` is a
    second, cess-type tax rate, taken only while ``billing.cess_on_new_bills`` is on (decision 12)."""

    procedure_master_id: Id = _id()
    journey_id: Id = _id()
    quantity: QuantityText = Decimal(1)
    entry_mode: Literal["exclusive", "inclusive"] = "exclusive"
    discount_pct: PercentText | None = None
    discount_amount: MoneyText | None = None
    corporate_discount_id: Id = _id()
    cess_tax_rate_id: Id = _id()
    comment: PlainText | None = Field(default=None, max_length=rules.REASON_MAX)


class ProcedureBillIn(_Shape):
    """A procedure bill of a visit; the preview takes the same body."""

    visit_id: Id = _id()
    payment_head_id: Id = _id()
    lines: list[ProcedureLineIn] = Field(default_factory=list, max_length=_LIST_BOUND)
