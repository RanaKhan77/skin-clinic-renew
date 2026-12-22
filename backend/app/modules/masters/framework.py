"""The master declaration and its validation (F-04-T1; tech spec #25 §Architecture, Open architecture
decision 1).

A ``MasterDef`` declares once what a master holds and allows; ``validate_row`` applies it to a
create, an edit or (F-04-T4) an import row, so the screen, the API and the import follow the same
rules: required fields, lengths, ranges, choices, references to active rows of the organisation,
uniqueness without regard to case, values that cannot change and locked values.
"""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date, time
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

from app.core.request_context import Actor
from app.models.base import CODE_LEN, NAME_LEN

FIELD_TYPES = (
    "text",
    "long_text",
    "code",
    "int",
    "money",
    "rate",
    "quantity",
    "bool",
    "date",
    "time",
    "choice",
    "ref",
    "file",
)
KINDS = ("simple", "rich")
# Decimal places and the digits before the point of Money, Rate and Quantity (app.models.base).
_DECIMALS = {"money": (2, 10), "rate": (3, 4), "quantity": (3, 9)}
_DEFAULT_LENGTH = {"text": NAME_LEN, "code": CODE_LEN}
# The range of an integer column (PostgreSQL ``integer``): a whole number outside it is refused as
# out of range rather than failing in the database (review F2 of F-04-T4).
INT_MIN, INT_MAX = -(2**31), 2**31 - 1
# The range of an id (PostgreSQL ``bigint`` primary keys), for references and files.
ID_MIN, ID_MAX = 1, 2**63 - 1
# A whole number as text: ASCII decimal digits only (no other script's digits, no superscripts).
_WHOLE = re.compile(r"[+-]?[0-9]{1,20}", re.ASCII)
# Changing these on a locked value (system_code set) is refused (PRD #25 req. 1).
LOCKED_FIELDS = ("name", "code")


@dataclass(frozen=True)
class FieldDef:
    name: str
    label: str
    type: str
    required: bool = False
    max_length: int | None = None
    minimum: Decimal | int | None = None
    maximum: Decimal | int | None = None
    choices: tuple[str, ...] = ()
    ref: str | None = None  # the key of the referenced master, for type "ref"
    unique: bool = False  # per organisation; text without regard to case
    in_list: bool = True
    importable: bool = True
    immutable: bool = False  # cannot change after create
    pattern: str | None = None
    pattern_help: str | None = None
    default: Any = None  # used on create when the field is not sent, and for a cleared value
    file_category: str | None = None  # for type "file": the stored file's category it must have


@dataclass(frozen=True)
class FieldError:
    field: str | None
    code: str
    message: str
    status: int = 422


@dataclass(frozen=True)
class MasterDef:
    key: str
    title: str
    group: str
    model: Any
    kind: str
    fields: tuple[FieldDef, ...]
    match_key: tuple[str, ...]
    search: tuple[str, ...]
    view: tuple[str, ...]
    manage: tuple[str, ...]
    system_values: tuple[tuple[str, str], ...] = ()  # (system_code, default name)
    # Unlocked values an organisation starts with (F-16: the call outcomes); given once, while the
    # organisation has no value of the master at all, so the clinic may rename or deactivate them.
    starting_values: tuple[str, ...] = ()
    # Import (F-04-T4): fields a row is matched on when it leaves every ``match_key`` field empty
    # (for example a medicine without an item code, by name); several matches are refused.
    fallback_match: tuple[str, ...] = ()
    display: str = "name"
    # A rule across fields, given the row's values after the change.
    check: Callable[[Mapping[str, Any]], FieldError | None] | None = None
    # Extra conditions on the values offered for new records (besides being active).
    options: Callable[[Session, Actor], list[ColumnElement[bool]]] | None = None
    # Run after a create and a reactivation (for example the bill series of a bill category).
    on_activate: Callable[[Session, Any], None] | None = None
    # Run on the sent values of a create before they are validated, to fill a value the master
    # derives (for example a medicine's item code from the number series when left empty).
    prepare: Callable[[Session, Actor, dict[str, Any]], None] | None = None
    field_map: dict[str, FieldDef] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "field_map", {f.name: f for f in self.fields})


@dataclass(frozen=True)
class Lookup:
    """A reference target that is not a master of this module (for example F-02's departments): a
    ``ref`` field may name it like a master. It is read and checked like a master's rows (of the
    organisation, of a branch the actor sees, offered when active and meeting ``options``), but it
    is maintained by its own feature."""

    key: str
    title: str
    model: Any
    display: str = "name"
    options: Callable[[Session, Actor], list[ColumnElement[bool]]] | None = None


# Filled by the catalogue: the non-master reference targets, by key.
LOOKUPS: dict[str, Lookup] = {}


def reference_target(masters: Mapping[str, MasterDef], key: str) -> MasterDef | Lookup:
    """The master or lookup a ``ref`` field names."""
    target = masters.get(key)
    return target if target is not None else LOOKUPS[key]


def option_clauses(db: Session, actor: Actor, mdef: MasterDef | Lookup) -> list[ColumnElement[bool]]:
    """The conditions a row must meet to be offered for a new record."""
    clauses: list[ColumnElement[bool]] = [mdef.model.is_active.is_(True)]
    if mdef.options is not None:
        clauses.extend(mdef.options(db, actor))
    return clauses


class _Invalid(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _decimal(value: Any, fdef: FieldDef) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, str, Decimal, float)):
        raise _Invalid("invalid_value", "Enter a number.")
    try:
        number = Decimal(str(value).strip()) if not isinstance(value, Decimal) else value
    except InvalidOperation:
        raise _Invalid("invalid_value", "Enter a number.") from None
    if not number.is_finite():
        raise _Invalid("invalid_value", "Enter a number.")
    places, digits = _DECIMALS[fdef.type]
    exponent = number.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -places:
        raise _Invalid("invalid_value", f"Use at most {places} decimal places.")
    if abs(number) >= Decimal(10) ** digits:
        raise _Invalid("out_of_range", "The number is too large.")
    return number.quantize(Decimal(1).scaleb(-places))


def whole_number(value: Any) -> int:
    """The one parse of a whole number (an int field, a reference or file id, an importer's own
    number such as a weekday), for the API and the import alike: an int (not a bool), a float only
    when it is whole, or text of ASCII decimal digits. Anything else is ``invalid_value``."""
    if isinstance(value, bool):
        raise _Invalid("invalid_value", "Enter a whole number.")
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and _WHOLE.fullmatch(value.strip()):
        return int(value.strip())
    raise _Invalid("invalid_value", "Enter a whole number.")


def bounded_whole(value: Any, minimum: int, maximum: int) -> int:
    """``whole_number`` within ``minimum`` and ``maximum`` (the column's range), else ``out_of_range``."""
    number = whole_number(value)
    if not minimum <= number <= maximum:
        raise _Invalid("out_of_range", f"Enter a whole number from {minimum} to {maximum}.")
    return number


def _text(value: Any, fdef: FieldDef) -> str | None:
    if not isinstance(value, str):
        raise _Invalid("invalid_value", "Enter text.")
    text = value.strip()
    if not text:
        return None
    limit = fdef.max_length or _DEFAULT_LENGTH.get(fdef.type)
    if limit is not None and len(text) > limit:
        raise _Invalid("too_long", f"Use at most {limit} characters.")
    if fdef.pattern is not None and not re.fullmatch(fdef.pattern, text):
        raise _Invalid("invalid_value", fdef.pattern_help or "This value has the wrong format.")
    return text


def _range(value: Any, fdef: FieldDef) -> None:
    if fdef.minimum is not None and value < fdef.minimum:
        raise _Invalid("out_of_range", f"Enter {fdef.minimum} or more.")
    if fdef.maximum is not None and value > fdef.maximum:
        raise _Invalid("out_of_range", f"Enter {fdef.maximum} or less.")


def coerce(fdef: FieldDef, value: Any) -> Any:
    """The stored value of ``value`` for ``fdef``, or ``_Invalid``. ``None`` means empty."""
    if value is None:
        return None
    kind = fdef.type
    result: Any
    if kind in ("text", "long_text", "code"):
        return _text(value, fdef)
    if kind in _DECIMALS:
        result = _decimal(value, fdef)
    elif kind == "int":
        result = bounded_whole(value, INT_MIN, INT_MAX)
    elif kind in ("ref", "file"):
        result = whole_number(value)
        if result < ID_MIN:
            raise _Invalid("invalid_value", "Choose a value from the list.")
        if result > ID_MAX:
            raise _Invalid("out_of_range", "This value was not found.")
    elif kind == "bool":
        if not isinstance(value, bool):
            raise _Invalid("invalid_value", "Choose yes or no.")
        return value
    elif kind == "date":
        try:
            return value if isinstance(value, date) else date.fromisoformat(str(value))
        except ValueError:
            raise _Invalid("invalid_value", "Enter a date (YYYY-MM-DD).") from None
    elif kind == "time":
        try:
            return value if isinstance(value, time) else time.fromisoformat(str(value))
        except ValueError:
            raise _Invalid("invalid_value", "Enter a time (HH:MM).") from None
    elif kind == "choice":
        if value not in fdef.choices:
            raise _Invalid("invalid_value", "Choose one of: " + ", ".join(fdef.choices) + ".")
        return value
    else:  # pragma: no cover - check_catalogue refuses unknown types
        raise _Invalid("invalid_value", "Unknown field type.")
    _range(result, fdef)
    return result


def _reference_error(
    db: Session,
    actor: Actor,
    fdef: FieldDef,
    value: int,
    current: Any,
    masters: Mapping[str, MasterDef],
    allow_inactive: bool = False,
) -> FieldError | None:
    """A reference must be a row of the organisation (else answered like a missing one, inv#2)
    that is offered for new records; a record may keep the value it already holds. With
    ``allow_inactive`` (the migration, which loads inactive and legacy rows) a row of the
    organisation that is not offered is accepted too."""
    if fdef.type == "file":
        from app.modules.files.models import StoredFile

        stored = db.get(StoredFile, value)
        if stored is None or stored.organisation_id != actor.organisation_id or not stored.is_active:
            return FieldError(fdef.name, "unknown_reference", "This file was not found.", 404)
        if fdef.file_category is not None and stored.category != fdef.file_category:
            return FieldError(
                fdef.name, "invalid_file", f"Choose a file uploaded as the {fdef.label.lower()}."
            )
        return None
    target = reference_target(masters, fdef.ref or "")
    row = db.get(target.model, value)
    branch_id = getattr(row, "branch_id", None)
    if (
        row is None
        or row.organisation_id != actor.organisation_id
        or (branch_id is not None and not actor.can_see_branch(branch_id))
    ):
        return FieldError(fdef.name, "unknown_reference", "This value was not found.", 404)
    if allow_inactive or (current is not None and getattr(current, fdef.name) == value):
        return None
    offered = db.scalar(
        select(target.model.id).where(target.model.id == value, *option_clauses(db, actor, target))
    )
    if offered is None:
        return FieldError(
            fdef.name, "inactive_reference", "This value is no longer offered. Choose another one."
        )
    return None


def _unique_error(
    db: Session, actor: Actor, mdef: MasterDef, fdef: FieldDef, value: Any, current: Any
) -> FieldError | None:
    model = mdef.model
    column = getattr(model, fdef.name)
    same = func.lower(column) == value.lower() if isinstance(value, str) else column == value
    query = select(model.id).where(model.organisation_id == actor.organisation_id, same)
    if current is not None:
        query = query.where(model.id != current.id)
    if db.scalar(query.limit(1)) is not None:
        return FieldError(fdef.name, "duplicate_value", f"This {fdef.label.lower()} is already in use.", 409)
    return None


def validate_row(
    db: Session,
    actor: Actor,
    mdef: MasterDef,
    data: Mapping[str, Any],
    *,
    current: Any = None,
    masters: Mapping[str, MasterDef],
    allow_inactive_refs: bool = False,
) -> tuple[dict[str, Any], list[FieldError]]:
    """Check ``data`` against the master's field list. On create (``current`` is None) every field
    is returned, with its default when not sent; on an edit only the fields sent. Returns the
    values to store and the errors (empty when the row is valid). ``allow_inactive_refs`` (off for
    the screens, the API and the import) accepts a reference to a row of the organisation that is
    not offered for new records: the migration loads inactive and legacy masters and the rows that
    point to them (F-05, tech spec #36 req. 5)."""
    errors: list[FieldError] = []
    cleaned: dict[str, Any] = {}
    for name in data:
        if name not in mdef.field_map:
            errors.append(FieldError(name, "unknown_field", "This field cannot be set."))
    for fdef in mdef.fields:
        if fdef.name not in data and current is not None:
            continue
        raw = data.get(fdef.name, fdef.default)
        try:
            value = coerce(fdef, raw)
        except _Invalid as exc:
            errors.append(FieldError(fdef.name, exc.code, exc.message))
            continue
        if value is None and fdef.default is not None:
            value = coerce(fdef, fdef.default)
        if value is None and fdef.required:
            errors.append(FieldError(fdef.name, "required", f"{fdef.label} is required."))
            continue
        if current is not None and fdef.immutable and value != getattr(current, fdef.name):
            errors.append(FieldError(fdef.name, "immutable_field", f"{fdef.label} cannot be changed."))
            continue
        cleaned[fdef.name] = value
    if current is not None and getattr(current, "system_code", None) is not None:
        for name in LOCKED_FIELDS:
            if name in cleaned and cleaned[name] != getattr(current, name):
                errors.append(
                    FieldError(
                        name, "locked_value", "The system needs this value: it cannot be renamed.", 409
                    )
                )
    if errors:
        return cleaned, errors
    for name, value in cleaned.items():
        fdef = mdef.field_map[name]
        if value is None:
            continue
        if fdef.type in ("ref", "file"):
            error = _reference_error(db, actor, fdef, value, current, masters, allow_inactive_refs)
        elif fdef.unique:
            error = _unique_error(db, actor, mdef, fdef, value, current)
        else:
            error = None
        if error is not None:
            errors.append(error)
    if not errors and mdef.check is not None:
        merged = {f.name: getattr(current, f.name) for f in mdef.fields} if current is not None else {}
        merged.update(cleaned)
        error = mdef.check(merged)
        if error is not None:
            errors.append(error)
    return cleaned, errors


def output(value: Any) -> Any:
    """A stored value as JSON: exact decimals as strings (inv#10), dates and times as ISO text."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (date, time)):
        return value.isoformat()
    return value
