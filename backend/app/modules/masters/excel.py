"""Excel import of every master (F-04-T4; REQ-MST-007, D-26; PRD #25 req. 9; tech spec #25
§Architecture req. 9, §Reuse (openpyxl with defusedxml), §Security implications (file upload)).

- **Template.** One ``.xlsx`` per master, built from its ``MasterDef``: sheet "Data" with one column
  per importable field (its label as the header) and sheet "Allowed values" with each choice list
  and the values offered for each reference. Text that could run as a formula is escaped with ``'``.
  Treatments have the extra columns "Rate" and "Rate from"; doctor timings are their own entry
  (``doctor-timings``).
- **Preview and save are stateless**: each receives the file. Both run the same code row by row in
  the request's transaction, each row in its own savepoint, so a preview reports exactly what a save
  would do; a preview then undoes everything (nothing is saved, no number is taken) and a save keeps
  the valid rows and skips the rows with errors.
- **Same rules as the screen**: each row goes through ``validate_row`` (required fields, lengths,
  ranges, choices, references to active rows of the organisation, uniqueness, values that cannot
  change, locked values), the master's ``prepare`` and ``on_activate`` hooks, the treatment rate rules
  of ``treatments.add_rate`` and the timing rules of ``doctors``. The caller needs the master's write
  rule (403 otherwise); the switch ``masters.excel_import`` off answers 409.
- **Matching.** A row is matched on the master's ``match_key``: the first key the row fills decides
  (code before name); a later key (name) matches only a row whose earlier key is empty, so a code is
  never taken over by another code. A matched row is updated (an inactive one stays inactive); a
  blank cell leaves its stored value unchanged. Otherwise the row is added. A key repeated in the
  file is an error on the later row. A row that fills no match key is matched on the master's
  ``fallback_match`` (a medicine without an item code, by name): one match updates it, none adds it
  (with the next item code), several are refused (``ambiguous_match``).
- **Unsafe files are refused** (422): not a zip, no workbook part, a macro part or macro workbook
  (``.xlsm``), larger than the setting ``files.max_upload_mb``, too large when unpacked, too many
  parts, rows or columns (technical guards against zip bombs, not business values), or a workbook the parser
  refuses (defusedxml forbids entity declarations). A cell holding a formula is a row error. The
  file is never stored; only its name, SHA-256 and counts reach the audit event.
"""

import hashlib
import io
import logging
import zipfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import Decimal
from typing import IO, Any

from openpyxl import Workbook, load_workbook
from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, Forbidden
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.modules.audit.service import record_event
from app.modules.masters import doctors, service, treatments
from app.modules.masters.billing import local_today
from app.modules.masters.catalogue import MASTERS
from app.modules.masters.framework import (
    FieldDef,
    FieldError,
    Lookup,
    MasterDef,
    _Invalid,
    bounded_whole,
    coerce,
    option_clauses,
    reference_target,
    validate_row,
)
from app.modules.masters.models.doctors import Doctor
from app.modules.org.models import Branch
from app.modules.settings.service import get_setting

log = logging.getLogger("app.masters.import")

MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DATA_SHEET = "Data"
ALLOWED_SHEET = "Allowed values"
SETTING = "masters.excel_import"
TIMINGS = "doctor-timings"
# Technical guards against oversized or crafted files, not business values.
MAX_ROWS = 5000
MAX_SHEET_ROWS = 50000  # rows read, empty ones included
MAX_PARTS = 1000
MAX_UNPACKED_BYTES = 100 * 1024 * 1024
MAX_ALLOWED_VALUES = 5000
# Columns read from the sheet: far more than any master has (review F4: a header at column XFD would
# make every row 16384 cells wide).
MAX_COLUMNS = 100
_WORKBOOK_PART = b"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"
_MACRO_MARKERS = (b"macroenabled", b"vbaproject", b"vnd.ms-office.vba")
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
_YES = ("yes", "y", "true", "1")
_NO = ("no", "n", "false", "0")
WEEKDAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
ACTIONS = ("add", "update", "unchanged")


def _file_error(message: str, code: str) -> AppError:
    return AppError(message, code=code, status_code=422, field="file")


class _AmbiguousMatch(Exception):
    def __init__(self, field: str, text: str) -> None:
        super().__init__(text)
        self.field = field
        self.text = text


class _CellError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class RowResult:
    action: str
    key: str | None
    errors: list[FieldError] = field(default_factory=list)


@dataclass(frozen=True)
class Upload:
    name: str | None
    data: bytes
    sha256: str


# --- Cells ----------------------------------------------------------------------------------------


def _safe(value: Any) -> Any:
    """Text the template writes: anything that a spreadsheet could run as a formula is escaped."""
    if isinstance(value, str) and value.startswith(_FORMULA_START):
        return "'" + value
    return value


def _text(value: Any) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, datetime):
        return value.date().isoformat() if value.time() == time(0) else value.isoformat()
    if isinstance(value, (date, time)):
        return value.isoformat()
    return str(value)


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _resolve(db: Session, actor: Actor, target: MasterDef | Lookup, value: Any) -> int:
    """The id of the row of ``target`` named by ``value`` (its display text or its code, without
    regard to case), of the actor's organisation and branches. An inactive row is returned too: the
    caller's ``validate_row`` refuses it for a new record and lets a record keep it."""
    model = target.model
    needle = _text(value).strip().lower()
    conditions: list[ColumnElement[bool]] = [func.lower(getattr(model, target.display)) == needle]
    if "code" in model.__table__.c:
        conditions.append(func.lower(model.code) == needle)
    rows = list(db.scalars(scoped(select(model), model, actor).where(or_(*conditions)).limit(10)))
    if not rows:
        raise _CellError("unknown_reference", "This value was not found.")
    if len(rows) > 1:
        # Several rows answer to the text (a name and another row's code, or names repeated across
        # branches): the one active row is meant, else the cell must be more precise.
        rows = [r for r in rows if r.is_active]
        if len(rows) != 1:
            raise _CellError("ambiguous_reference", "More than one value has this name: use its code.")
    return int(rows[0].id)


def cell_input(db: Session, actor: Actor, fdef: FieldDef, value: Any) -> Any:
    """A cell's value as the API would receive it for ``fdef`` (``None`` when blank); the field's
    own rules are then applied by ``validate_row`` or ``coerce``."""
    if _blank(value):
        return None
    kind = fdef.type
    if kind in ("text", "long_text", "code"):
        return _text(value).strip()
    if kind in ("money", "rate", "quantity"):
        return str(value) if isinstance(value, float) else value
    if kind == "int":
        return value  # parsed and bounded by coerce (framework.whole_number)
    if kind == "bool":
        word = _text(value).strip().lower() if isinstance(value, (str, int)) else None
        if isinstance(value, bool):
            return value
        if word in _YES:
            return True
        if word in _NO:
            return False
        return value
    if kind == "date":
        return value.date() if isinstance(value, datetime) else value
    if kind == "time":
        return value.time() if isinstance(value, datetime) else value
    if kind == "choice":
        text = _text(value).strip()
        return next((c for c in fdef.choices if c.lower() == text.lower()), text)
    if kind == "ref":
        return _resolve(db, actor, reference_target(MASTERS, fdef.ref or ""), value)
    raise _CellError("invalid_value", "This field cannot be imported.")


# --- Importers ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Column:
    name: str
    label: str
    fdef: FieldDef


class Importer:
    """What one importable entry holds: its columns, who may import it and how a row is saved."""

    key: str
    title: str
    table: str
    columns: tuple[Column, ...]

    def check_manage(self, actor: Actor) -> None:
        raise NotImplementedError

    def allowed_values(self, db: Session, actor: Actor) -> list[tuple[str, list[Any]]]:
        raise NotImplementedError

    def __init__(self) -> None:
        # The key of each row read so far, with its row number: a later row with the same key is
        # refused (each file is read by a fresh importer).
        self.seen: dict[str, int] = {}

    def process(
        self, db: Session, actor: Actor, number: int, cells: Mapping[str, Any], formulas: set[str]
    ) -> RowResult:
        raise NotImplementedError

    def _repeats(self, key: str, number: int) -> int | None:
        """The earlier row with ``key``, or None (and ``number`` is noted for ``key``)."""
        earlier = self.seen.get(key)
        if earlier is None:
            self.seen[key] = number
        return earlier

    def _inputs(
        self, db: Session, actor: Actor, cells: Mapping[str, Any], formulas: set[str]
    ) -> tuple[dict[str, Any], list[FieldError]]:
        data: dict[str, Any] = {}
        errors: list[FieldError] = []
        for column in self.columns:
            if column.name in formulas:
                errors.append(FieldError(column.name, "formula_not_allowed", "Paste values, not formulas."))
                continue
            try:
                value = cell_input(db, actor, column.fdef, cells.get(column.name))
            except _CellError as exc:
                errors.append(FieldError(column.name, exc.code, exc.message))
                continue
            if value is not None:
                data[column.name] = value
        return data, errors


def _options(db: Session, actor: Actor, target: MasterDef | Lookup) -> list[Any]:
    model = target.model
    display = getattr(model, target.display)
    query = scoped(select(display), model, actor).where(*option_clauses(db, actor, target))
    return list(db.scalars(query.order_by(func.lower(display)).limit(MAX_ALLOWED_VALUES)))


def _allowed(db: Session, actor: Actor, column: Column) -> list[Any] | None:
    fdef = column.fdef
    if fdef.type == "choice":
        return list(fdef.choices)
    if fdef.type == "bool":
        return ["yes", "no"]
    if fdef.type == "ref":
        return _options(db, actor, reference_target(MASTERS, fdef.ref or ""))
    return None


# Treatments: a rate and the date it applies from (default today), added as a dated rate.
_RATE = FieldDef("rate", "Rate", "money", minimum=Decimal(0))
_RATE_FROM = FieldDef("rate_from", "Rate from", "date")
_EXTRA_COLUMNS: dict[str, tuple[FieldDef, ...]] = {"treatments": (_RATE, _RATE_FROM)}
_RATE_FIELDS = {"amount": "rate", "effective_from": "rate_from"}


class MasterImporter(Importer):
    def __init__(self, mdef: MasterDef) -> None:
        super().__init__()
        self.mdef = mdef
        self.key = mdef.key
        self.title = mdef.title
        self.table = mdef.model.__tablename__
        fields = [f for f in mdef.fields if f.importable] + list(_EXTRA_COLUMNS.get(mdef.key, ()))
        self.columns = tuple(Column(f.name, f.label, f) for f in fields)

    def check_manage(self, actor: Actor) -> None:
        if not service.can_manage(actor, self.mdef):
            raise Forbidden("You do not have permission to change this master.")

    def allowed_values(self, db: Session, actor: Actor) -> list[tuple[str, list[Any]]]:
        lists = []
        for column in self.columns:
            values = _allowed(db, actor, column)
            if values is not None:
                lists.append((column.label, values))
        return lists

    def _lookup(
        self, db: Session, actor: Actor, name: str, text: str, conditions: list[ColumnElement[bool]]
    ) -> Any:
        """The one eligible record whose ``name`` equals ``text`` without regard to case, or None.
        Eligibility is part of the query; more than one eligible record refuses the row
        (``ambiguous_match``) for every key, unique or not (the one matching rule, TL record O3)."""
        model = self.mdef.model
        query = scoped(select(model), model, actor).where(
            func.lower(getattr(model, name)) == text.lower(), *conditions
        )
        records = list(db.scalars(query.order_by(model.id).limit(2)))
        if len(records) > 1:
            raise _AmbiguousMatch(name, text)
        return records[0] if records else None

    def _match(
        self, db: Session, actor: Actor, data: Mapping[str, Any]
    ) -> tuple[Any, str | None, tuple[str, str] | None]:
        """The existing record the row matches, the field it matched on, and the row's key (the
        first key field it fills, with its text)."""
        model = self.mdef.model
        keys = self.mdef.match_key
        first: tuple[str, str] | None = None
        for index, name in enumerate(keys):
            value = data.get(name)
            if _blank(value):
                continue
            text = _text(value).strip()
            if first is None:
                first = (name, text)
            # A later key (the name) is eligible only on records whose earlier keys (the code) are
            # empty when the row fills them: a code is never taken over by another.
            eligible = [getattr(model, earlier).is_(None) for earlier in keys[:index] if earlier in data]
            record = self._lookup(db, actor, name, text, eligible)
            if record is not None:
                return record, name, first
        if first is None:
            # No match key filled (a medicine without an item code): match on the fallback fields,
            # so a repeated import updates rather than duplicates.
            for name in self.mdef.fallback_match:
                value = data.get(name)
                if _blank(value):
                    continue
                text = _text(value).strip()
                record = self._lookup(db, actor, name, text, [])
                return record, (name if record is not None else None), (name, text)
        return None, None, first

    def process(
        self, db: Session, actor: Actor, number: int, cells: Mapping[str, Any], formulas: set[str]
    ) -> RowResult:
        mdef = self.mdef
        data, errors = self._inputs(db, actor, cells, formulas)
        failed = {e.field for e in errors}
        rate = rate_from = None
        if mdef.key in _EXTRA_COLUMNS:  # another master may have a field named "rate" (investigations)
            rate, rate_from = data.pop("rate", None), data.pop("rate_from", None)
        try:
            current, matched_on, key = self._match(db, actor, data)
        except _AmbiguousMatch as exc:
            message = "More than one record has this name: enter its code to choose one."
            errors.append(FieldError(exc.field, "ambiguous_match", message))
            return RowResult("update", exc.text, errors)
        if matched_on is not None:
            # The value the row was matched on (equal without regard to case) keeps its stored
            # spelling: a code typed in another case is the same code, not a change.
            del data[matched_on]
        result = RowResult("update" if current is not None else "add", key[1] if key else None, errors)
        if key is not None:
            earlier = self._repeats(f"{key[0]}:{key[1].lower()}", number)
            if earlier is not None:
                errors.append(FieldError(key[0], "duplicate_in_file", f"This row repeats row {earlier}."))
                return result
        if current is None and mdef.prepare is not None:
            mdef.prepare(db, actor, data)
        cleaned, problems = validate_row(db, actor, mdef, data, current=current, masters=MASTERS)
        errors.extend(p for p in problems if p.field not in failed)
        amount, day = self._rate(db, actor, rate, rate_from, errors, failed)
        if errors:
            return result
        if current is None:
            current = mdef.model(organisation_id=actor.organisation_id, is_active=True, **cleaned)
            db.add(current)
            db.flush()
            if mdef.on_activate is not None:
                mdef.on_activate(db, current)
        else:
            changes = {n: v for n, v in cleaned.items() if getattr(current, n) != v}
            for name, value in changes.items():
                setattr(current, name, value)
            if changes:
                db.flush()
            else:
                result.action = "unchanged"
        if amount is not None and day is not None:
            in_force = treatments.rate_on(db, current.id, day)
            if in_force is None or in_force.amount != amount:
                try:
                    treatments.add_rate(db, actor, current.id, amount, day)
                except AppError as exc:
                    field_name = _RATE_FIELDS.get(exc.field or "", exc.field)
                    errors.append(FieldError(field_name, exc.code, exc.message))
                    return result
                if result.action == "unchanged":
                    result.action = "update"
        return result

    def _rate(
        self, db: Session, actor: Actor, rate: Any, rate_from: Any, errors: list[FieldError], failed: set[Any]
    ) -> tuple[Decimal | None, date | None]:
        if rate is None and rate_from is None:
            return None, None
        try:
            amount = coerce(_RATE, rate)
        except _Invalid as exc:
            errors.append(FieldError("rate", exc.code, exc.message))
            amount = None
        try:
            day = coerce(_RATE_FROM, rate_from)
        except _Invalid as exc:
            errors.append(FieldError("rate_from", exc.code, exc.message))
            day = None
        if rate is None and "rate" not in failed:
            errors.append(FieldError("rate", "required", "Enter the rate for this date."))
        if rate_from is None and "rate_from" not in failed:
            day = local_today(db, actor.organisation_id)
        return amount, day


_TIMING_COLUMNS = (
    FieldDef("doctor", "Doctor", "text", required=True),
    FieldDef("branch", "Branch", "code", required=True),
    FieldDef("weekday", "Weekday", "text", required=True),
    FieldDef("start_time", "Start", "time", required=True),
    FieldDef("end_time", "End", "time", required=True),
    FieldDef("slot_minutes", "Slot (minutes)", "int", minimum=1, maximum=doctors.MAX_SLOT_MINUTES),
    FieldDef("break_start", "Break start", "time"),
    FieldDef("break_end", "Break end", "time"),
    FieldDef("valid_from", "Valid from", "date"),
    FieldDef("valid_to", "Valid to", "date"),
)


def _weekday(value: Any) -> int:
    """A weekday by English name or by number 0 (Monday) to 6 (Sunday), through the one bounded
    whole-number parse (``framework.bounded_whole``)."""
    if isinstance(value, str):
        text = value.strip().lower()
        for index, name in enumerate(WEEKDAY_NAMES):
            if text in (name.lower(), name[:3].lower()):
                return index
    try:
        return bounded_whole(value, min(doctors.WEEKDAYS), max(doctors.WEEKDAYS))
    except _Invalid:
        raise _Invalid("invalid_value", "Choose a weekday from Monday (0) to Sunday (6).") from None


class TimingsImporter(Importer):
    """Doctors' weekly timings, matched on doctor (name), branch (code), weekday and start time."""

    key = TIMINGS
    title = "Doctor timings"
    table = "doctor_schedule"
    columns = tuple(Column(f.name, f.label, f) for f in _TIMING_COLUMNS)

    def check_manage(self, actor: Actor) -> None:
        if not service.can_manage(actor, MASTERS[doctors.KEY]):
            raise Forbidden("You do not have permission to change this master.")

    def allowed_values(self, db: Session, actor: Actor) -> list[tuple[str, list[Any]]]:
        branches = scoped(select(Branch.code), Branch, actor).where(Branch.is_active.is_(True))
        if not actor.all_branches:
            branches = branches.where(Branch.id.in_(actor.branch_ids))
        return [
            ("Doctor", _options(db, actor, MASTERS[doctors.KEY])),
            ("Branch", list(db.scalars(branches.order_by(Branch.code)))),
            ("Weekday", list(WEEKDAY_NAMES)),
        ]

    def _doctor(self, db: Session, actor: Actor, name: str) -> Doctor:
        query = scoped(select(Doctor), Doctor, actor).where(func.lower(Doctor.name) == name.lower())
        doctor = db.scalar(query)
        if doctor is None:
            raise _CellError("unknown_reference", "This doctor was not found.")
        return doctor

    def _branch(self, db: Session, actor: Actor, code: str) -> Branch:
        query = scoped(select(Branch), Branch, actor).where(func.lower(Branch.code) == code.lower())
        branch = db.scalar(query)
        if branch is None or not actor.can_see_branch(branch.id):
            raise _CellError("unknown_reference", "This branch was not found.")
        return branch

    def process(
        self, db: Session, actor: Actor, number: int, cells: Mapping[str, Any], formulas: set[str]
    ) -> RowResult:
        data, errors = self._inputs(db, actor, cells, formulas)
        failed = {e.field for e in errors}
        values: dict[str, Any] = {}
        for column in self.columns:
            name = column.name
            if name in failed:
                continue
            raw = data.get(name)
            if raw is None:
                if column.fdef.required:
                    errors.append(FieldError(name, "required", f"{column.label} is required."))
                continue
            try:
                values[name] = _weekday(raw) if name == "weekday" else coerce(column.fdef, raw)
            except _Invalid as exc:
                errors.append(FieldError(name, exc.code, exc.message))
        doctor = branch = None
        for name, find in (("doctor", self._doctor), ("branch", self._branch)):
            if name in values:
                try:
                    found = find(db, actor, values[name])
                except _CellError as exc:
                    errors.append(FieldError(name, exc.code, exc.message))
                    continue
                if name == "doctor":
                    doctor = found
                else:
                    branch = found
        key_parts = [values.get(n) for n in ("doctor", "branch", "weekday", "start_time")]
        key = " / ".join(_text(p) for p in key_parts if p is not None) or None
        result = RowResult("add", key, errors)
        if errors or doctor is None or branch is None:
            return result
        earlier = self._repeats(f"{doctor.id}/{branch.id}/{values['weekday']}/{values['start_time']}", number)
        if earlier is not None:
            errors.append(FieldError("start_time", "duplicate_in_file", f"This row repeats row {earlier}."))
            return result
        timing_values: dict[str, Any] = {n: values.get(n) for n in doctors._TIMING_FIELDS}
        timing = doctors.TimingRow(**timing_values)
        try:
            result.action = doctors.import_timing(db, actor, doctor, branch.id, timing)
        except AppError as exc:
            field_name = exc.field if exc.field in values or exc.field in ("doctor", "branch") else None
            errors.append(FieldError(field_name, exc.code, exc.message))
        return result


def importer_for(key: str) -> Importer:
    if key == TIMINGS:
        return TimingsImporter()
    return MasterImporter(service.get_master(key))


# --- Files ----------------------------------------------------------------------------------------


def _check_enabled(db: Session, actor: Actor) -> None:
    if not get_setting(SETTING, organisation_id=actor.organisation_id, db=db):
        raise Conflict("Excel import is switched off in Settings.", code="import_disabled")


def _ready(db: Session, actor: Actor, key: str) -> Importer:
    """The importer of ``key`` (404 when unknown), after the write rule (403) and the switch (409)."""
    importer = importer_for(key)
    importer.check_manage(actor)
    _check_enabled(db, actor)
    return importer


def read_upload(db: Session, actor: Actor, stream: IO[bytes], name: str | None) -> Upload:
    """Read an uploaded workbook within the setting ``files.max_upload_mb`` and check its container."""
    max_mb = int(get_setting("files.max_upload_mb", organisation_id=actor.organisation_id, db=db))
    limit = max_mb * 1024 * 1024
    data = stream.read(limit + 1)
    if len(data) > limit:
        raise _file_error(f"The file is larger than {max_mb} MB.", "file_too_large")
    check_container(data)
    return Upload(name=(name or "")[:255] or None, data=data, sha256=hashlib.sha256(data).hexdigest())


def check_container(data: bytes) -> None:
    """An ``.xlsx`` workbook: a zip within the unpacking guards, with a workbook part and no macro."""
    if not data:
        raise _file_error("The file is empty.", "invalid_file")
    # Any failure reading the container (not a zip, a missing part, an encrypted entry, an unknown
    # compression method, a damaged stream) is an unreadable file, never a server error (review F1).
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        parts = archive.infolist()
    except Exception:  # every zipfile failure: the file is not a workbook
        raise _file_error("Upload an Excel workbook (.xlsx).", "invalid_file") from None
    if len(parts) > MAX_PARTS or sum(p.file_size for p in parts) > MAX_UNPACKED_BYTES:
        raise _file_error("The workbook is too large when unpacked.", "file_too_large")
    if any(any(m in p.filename.lower().encode() for m in _MACRO_MARKERS) for p in parts):
        raise _file_error("A workbook with macros cannot be imported: save it as .xlsx.", "macro_not_allowed")
    try:
        types = archive.read("[Content_Types].xml")
    except Exception:  # missing, encrypted, unknown method or damaged: unreadable
        raise _file_error("Upload an Excel workbook (.xlsx).", "invalid_file") from None
    if any(m in types.lower() for m in _MACRO_MARKERS):
        raise _file_error("A workbook with macros cannot be imported: save it as .xlsx.", "macro_not_allowed")
    if _WORKBOOK_PART not in types:
        raise _file_error("Upload an Excel workbook (.xlsx).", "invalid_file")


@dataclass
class _Row:
    number: int
    cells: dict[str, Any]
    formulas: set[str]


def _header_map(importer: Importer, header: Iterable[Any]) -> dict[int, str]:
    by_text = {}
    for column in importer.columns:
        by_text[column.label.lower()] = column.name
        by_text[column.name.lower()] = column.name
    mapping: dict[int, str] = {}
    for index, value in enumerate(header):
        if _blank(value):
            continue
        text = _text(value).strip()
        name = by_text.get(text.lower())
        if name is None:
            raise AppError(
                f"The column \"{text}\" is not a field of this master. Use the template's columns.",
                code="unknown_column", status_code=422, field=text,
            )  # fmt: skip
        if name in mapping.values():
            raise AppError(
                f'The column "{text}" appears twice.', code="duplicate_column", status_code=422, field=text
            )
        mapping[index] = name
    if not mapping:
        raise _file_error("The first row must hold the column headers of the template.", "invalid_file")
    return mapping


def _read_rows(importer: Importer, data: bytes) -> list[_Row]:
    """The non-empty data rows of the sheet "Data" (or the first sheet), with formula cells marked.
    Any parser failure (including a refused entity declaration) is an unreadable file."""
    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=False, keep_links=False)
        try:
            sheet = workbook[DATA_SHEET] if DATA_SHEET in workbook.sheetnames else workbook.worksheets[0]
            declared = getattr(sheet, "max_column", None)
            header = next(sheet.iter_rows(max_row=1, max_col=MAX_COLUMNS + 1, values_only=True), None)
            header = tuple(header or ())
            if (isinstance(declared, int) and declared > MAX_COLUMNS) or any(
                not _blank(v) for v in header[MAX_COLUMNS:]
            ):
                raise _file_error(
                    f"The sheet is wider than {MAX_COLUMNS} columns: use the template's columns.",
                    "too_many_columns",
                )
            mapping = _header_map(importer, header)
            width = max(mapping) + 1
            rows: list[_Row] = []
            for number, cells in enumerate(sheet.iter_rows(min_row=2, max_col=width), start=2):
                if number - 1 > MAX_SHEET_ROWS:
                    raise _file_error(f"Import at most {MAX_ROWS} rows at a time.", "too_many_rows")
                values: dict[str, Any] = {}
                formulas: set[str] = set()
                for index, cell in enumerate(cells):
                    name = mapping.get(index)
                    if name is None or _blank(cell.value):
                        continue
                    if getattr(cell, "data_type", None) == "f":
                        formulas.add(name)
                    values[name] = cell.value
                if not values:
                    continue
                if len(rows) >= MAX_ROWS:
                    raise _file_error(f"Import at most {MAX_ROWS} rows at a time.", "too_many_rows")
                rows.append(_Row(number, values, formulas))
            return rows
        finally:
            workbook.close()
    except AppError:
        raise
    except Exception:  # any parser failure, a refused entity declaration included: unreadable
        raise _file_error(
            "This workbook could not be read. Save it again as .xlsx.", "invalid_file"
        ) from None


# --- Template, preview, save ----------------------------------------------------------------------


def template(db: Session, actor: Actor, key: str) -> bytes:
    importer = _ready(db, actor, key)
    workbook = Workbook()
    data = workbook.active
    assert data is not None
    data.title = DATA_SHEET
    data.append([_safe(c.label) for c in importer.columns])
    data.freeze_panes = "A2"
    allowed = workbook.create_sheet(ALLOWED_SHEET)
    lists = importer.allowed_values(db, actor)
    for col, (label, values) in enumerate(lists, start=1):
        allowed.cell(row=1, column=col, value=_safe(label))
        for row, value in enumerate(values, start=2):
            allowed.cell(row=row, column=col, value=_safe(value))
    out = io.BytesIO()
    workbook.save(out)
    return out.getvalue()


def _run(db: Session, actor: Actor, importer: Importer, upload: Upload) -> dict[str, Any]:
    rows = _read_rows(importer, upload.data)
    report_rows: list[dict[str, Any]] = []
    counts = {"rows": len(rows), "add": 0, "update": 0, "unchanged": 0, "errors": 0}
    for row in rows:
        savepoint = db.begin_nested()
        try:
            result = importer.process(db, actor, row.number, row.cells, row.formulas)
        except AppError as exc:
            savepoint.rollback()
            result = RowResult("add", None, [FieldError(exc.field, exc.code, exc.message)])
        except IntegrityError:
            savepoint.rollback()
            result = RowResult(
                "add", None, [FieldError(None, "duplicate_value", "This value is already in use.")]
            )
        except Exception as exc:  # the row backstop (TL record O2): never fail the whole file
            # Any other failure on this row (a database error included): the row is skipped and the
            # others stay. Only the exception type is logged, never a cell's content.
            savepoint.rollback()
            log.warning("Import row %s of %s not saved: %s", row.number, importer.key, type(exc).__name__)
            result = RowResult(
                "add",
                None,
                [FieldError(None, "row_not_saved", "This row could not be saved: check its values.")],
            )
        else:
            if result.errors:
                savepoint.rollback()
            else:
                savepoint.commit()
        if result.errors:
            counts["errors"] += 1
        else:
            counts[result.action] += 1
        report_rows.append(
            {
                "row": row.number,
                "action": result.action,
                "key": result.key,
                "errors": [{"field": e.field, "code": e.code, "message": e.message} for e in result.errors],
            }
        )
    return {"master": importer.key, "file_name": upload.name, "rows": report_rows, "counts": counts}


def prepare(
    db: Session, actor: Actor, key: str, stream: IO[bytes], name: str | None
) -> tuple[Importer, Upload]:
    importer = _ready(db, actor, key)
    return importer, read_upload(db, actor, stream, name)


def preview(db: Session, actor: Actor, key: str, stream: IO[bytes], name: str | None) -> dict[str, Any]:
    """Every row's action and errors; nothing is kept (the rows run in a savepoint that is undone)."""
    importer, upload = prepare(db, actor, key, stream, name)
    outer = db.begin_nested()
    try:
        return _run(db, actor, importer, upload)
    finally:
        outer.rollback()


def save(db: Session, actor: Actor, importer: Importer, upload: Upload) -> dict[str, Any]:
    """Save the valid rows together and skip the rows with errors; audited as one import event."""
    report = _run(db, actor, importer, upload)
    counts = report["counts"]
    record_event(
        db,
        "masters.import",
        organisation_id=actor.organisation_id,
        user_id=actor.user_id,
        branch_id=actor.active_branch_id,
        table_name=importer.table,
        description=f"Excel import of {importer.title}",
        ip_address=actor.ip_address,
        after={
            "master": importer.key,
            "file_name": upload.name,
            "sha256": upload.sha256,
            "rows": counts["rows"],
            "added": counts["add"],
            "updated": counts["update"],
            "unchanged": counts["unchanged"],
            "skipped": counts["errors"],
        },
    )
    db.flush()
    return {**report, "saved": counts["add"] + counts["update"], "skipped": counts["errors"]}
