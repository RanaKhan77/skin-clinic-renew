"""Patient rules without a database (F-06-T1; tech spec #44 §Architecture, module layout).

One semantic authority for each rule, unit-tested directly in tests/test_patient_rules.py:

- ``normalise_mobile`` (VR-006): an Indian number (10 digits, optionally after ``+91``, ``91`` or
  ``0``) becomes ``+91`` and the 10 digits; a number after ``+`` and another country code becomes
  ``+`` and its 8 to 15 digits; anything else cannot be normalised (``None``).
- ``normalise_name`` and ``similar_names`` (BR-REG-006, the written rule): lower case, letters and
  spaces only, a leading title and one-letter initials removed; two names are similar when they
  share a word of three or more letters, or when a word of one and a word of the other begin with
  the same three letters.
- ``date_of_birth_from_age`` and ``age_on`` (VR-008, A.2 ``dobvalidstatus``).
- ``same_birth``: the same date when both dates are exact, the same year when either is estimated.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

INDIA_CODE = "91"
INDIA_DIGITS = 10
FOREIGN_MIN_DIGITS = 8
FOREIGN_MAX_DIGITS = 15
# Spacing a person types inside a phone number.
_PHONE_SPACING = re.compile(r"[\s\-().]")
# Titles removed from the start of a name before comparing (BR-REG-006; A.2 9.14.1).
TITLES = frozenset({"mr", "mrs", "ms", "miss", "dr"})
SIMILAR_PREFIX = 3
# A technical guard so a date of birth stays a real calendar date, not a business limit.
MAX_AGE = 150


def phone_digits(value: str | None) -> str | None:
    """The digits of a typed phone number with its spacing removed, a leading ``+`` kept; ``None``
    when anything else is in it."""
    if value is None:
        return None
    text = _PHONE_SPACING.sub("", value)
    plus = text.startswith("+")
    digits = text[1:] if plus else text
    if not digits.isascii() or not digits.isdigit():
        return None
    return ("+" if plus else "") + digits


def normalise_mobile(value: str | None) -> str | None:
    text = phone_digits(value)
    if not text:
        return None
    if text.startswith("+"):
        digits = text[1:]
        if digits.startswith(INDIA_CODE):
            return "+" + digits if len(digits) == len(INDIA_CODE) + INDIA_DIGITS else None
        return "+" + digits if FOREIGN_MIN_DIGITS <= len(digits) <= FOREIGN_MAX_DIGITS else None
    if len(text) == INDIA_DIGITS:
        return "+" + INDIA_CODE + text
    if len(text) == INDIA_DIGITS + len(INDIA_CODE) and text.startswith(INDIA_CODE):
        return "+" + text
    if len(text) == INDIA_DIGITS + 1 and text.startswith("0"):
        return "+" + INDIA_CODE + text[1:]
    return None


def normalise_name(value: str | None) -> list[str]:
    if not value:
        return []
    text = value.lower().replace("'", "").replace("’", "")
    text = "".join(ch if ch.isalpha() else " " for ch in text)
    words = text.split()
    if words and words[0] in TITLES:
        words = words[1:]
    return [w for w in words if len(w) > 1]


def similar_names(first: str | None, second: str | None) -> bool:
    one = [w for w in normalise_name(first) if len(w) >= SIMILAR_PREFIX]
    two = [w for w in normalise_name(second) if len(w) >= SIMILAR_PREFIX]
    if set(one) & set(two):
        return True
    return bool({w[:SIMILAR_PREFIX] for w in one} & {w[:SIMILAR_PREFIX] for w in two})


def _years_before(day: date, years: int) -> date:
    try:
        return day.replace(year=day.year - years)
    except ValueError:  # 29 February in a year without it
        return day.replace(year=day.year - years, day=28)


def date_of_birth_from_age(age: int, today: date) -> date:
    """Today less ``age`` years (stored with ``dob_is_estimated``)."""
    if not 0 <= age <= MAX_AGE:
        raise ValueError(f"An age must be between 0 and {MAX_AGE}.")
    return _years_before(today, age)


def age_on(date_of_birth: date | None, today: date) -> int | None:
    if date_of_birth is None:
        return None
    years = today.year - date_of_birth.year
    if _years_before(today, years) < date_of_birth:
        years -= 1
    return years


def same_birth(
    first: date | None, first_estimated: bool, second: date | None, second_estimated: bool
) -> bool:
    if first is None or second is None:
        return False
    if first_estimated or second_estimated:
        return first.year == second.year
    return first == second


# --- Charges due at a visit (F-06-T2; PRD #44 req. 7; tech spec #44 charges rule) -----------------
#
# One authority for the preview and the visit. Counted per doctor (Product Owner decision S1): only
# the patient's earlier visits with the same doctor count. A free revisit needs an earlier visit whose
# consultation was charged (above 0) within ``free_consultation_days`` days before today, the day of
# that visit included; empty or 0 days: always charged. The registration fee is not due again while an
# earlier visit that charged it lies within ``registration_validity_days`` days; an empty or 0
# validity charges it only at the first visit to that doctor. An empty fee is 0. Amounts are exact
# decimals of the doctor master, never rounded here (F-11 rounds bill totals; inv#10).

FREE_REVISIT = "free_revisit"
REGISTRATION_VALID = "registration_valid"
ZERO = Decimal("0.00")
CENTS = Decimal("0.01")


@dataclass(frozen=True)
class DoctorFees:
    consultation_fee: Decimal | None
    free_consultation_days: int | None
    registration_fee: Decimal | None
    registration_validity_days: int | None


@dataclass(frozen=True)
class EarlierVisit:
    """An earlier active visit of the patient with the same doctor, dated in the branch's time zone."""

    day: date
    consultation_fee_due: Decimal
    registration_fee_due: Decimal


@dataclass(frozen=True)
class Charges:
    consultation_fee_due: Decimal
    consultation_fee_note: str | None
    registration_fee_due: Decimal
    registration_fee_note: str | None


def _amount(value: Decimal | None) -> Decimal:
    """A fee as an exact amount with two decimals (numeric(12,2) already holds no more)."""
    return ZERO if value is None else value.quantize(CENTS)


def _within(day: date, today: date, days: int) -> bool:
    return 0 <= (today - day).days <= days


def charges_due(fees: DoctorFees, earlier: Sequence[EarlierVisit], today: date) -> Charges:
    past = [v for v in earlier if v.day <= today]
    consultation, consultation_note = _amount(fees.consultation_fee), None
    free_days = fees.free_consultation_days or 0
    if consultation > 0 and free_days > 0:
        if any(v.consultation_fee_due > 0 and _within(v.day, today, free_days) for v in past):
            consultation, consultation_note = ZERO, FREE_REVISIT
    registration, registration_note = _amount(fees.registration_fee), None
    validity = fees.registration_validity_days or 0
    if registration > 0:
        if validity > 0:
            still_valid = any(v.registration_fee_due > 0 and _within(v.day, today, validity) for v in past)
        else:
            still_valid = bool(past)  # charged only at the first visit to this doctor
        if still_valid:
            registration, registration_note = ZERO, REGISTRATION_VALID
    return Charges(consultation, consultation_note, registration, registration_note)
