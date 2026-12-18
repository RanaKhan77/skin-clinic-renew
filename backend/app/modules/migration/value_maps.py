"""Value maps: free-text lists of the source become masters (F-05-T05 mechanism; PRD #36 req. 7;
REQ-MD-005; tech spec #36 §Architecture req. 7).

A ``ValueMapKind`` names the source columns that hold one list as free text and the master it
becomes. ``build_value_map`` reads only the distinct values of those columns with their counts
(never whole rows), and keeps one ``migration_value_map`` row per normalised old value (trimmed,
inner spaces collapsed, case-folded):

- a value marked ``not_a_value`` (for example ``NIL`` for payment modes) maps to nothing;
- otherwise it is proposed to the existing value of the same normalised name, or to the locked value
  whose default name it equals (``system_code``, F-04), and else a new master value is created from
  the old text ("built from the distinct values found") through F-04's ``validate_row`` for its
  master (with its ``prepare`` and ``on_activate``); an old value that breaks a rule of the master
  is not created but left without a target and listed (rule code and field, never the value);
- an empty value maps to ``empty_as`` when the kind names one; with no usable text it is left
  without a target for the clinic (``proposed_by`` ``none``);
- a row the clinic reviewed (``reviewed_at`` set) is never re-proposed; only its count is refreshed.

``resolve_value`` gives the loaders the target of an old value. The kinds themselves, with their
F-02 and F-04 homes, are declared with the loaders (``loaders/lists.py``; ``role_template`` in
``loaders/access.py``). A source column the kind names but the source lacks is listed
(``value_map_column_missing``), not a stop: the history tables' column names are drafted from
A.2 and corrected at the first real trial.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select

from app.core.request_context import Actor
from app.models.base import NAME_LEN
from app.modules.masters.catalogue import MASTERS
from app.modules.masters.framework import MasterDef, validate_row
from app.modules.migration import columns as colreg
from app.modules.migration.engine import RunContext, RunStopped
from app.modules.migration.models import MigrationValueMap


@dataclass(frozen=True)
class ValueMapKind:
    code: str  # one of models.VALUE_MAP_KINDS
    sources: tuple[tuple[str, str], ...]  # (source table, column)
    target_model: Any  # a master with ``name`` (and optionally ``system_code``)
    not_a_value: frozenset[str] = frozenset()  # normalised old values that map to nothing
    empty_as: str | None = None  # the value an empty old value maps to
    # The values an old value may be proposed to (normalised name -> id); default: every value of
    # the target master, locked values also by their default name.
    candidates: Callable[[RunContext], dict[str, int]] | None = None
    # False: an old value that matches nothing is left without a target (``proposed_by`` none)
    # instead of becoming a new master value (for example ``role_template``).
    create_missing: bool = True
    # Only the old values whose normalised text passes (for example the bill counters of
    # ``Tbl_Codes``); default: every value.
    include: Callable[[str], bool] | None = None
    # Values that do not come from a column: (display text, rows, source), for example
    # "Consumables" when the consumables bill table has rows.
    extra: Callable[[RunContext], list[tuple[str, int, str]]] | None = None
    # Values besides the name that a new master value built from the old text needs (for example
    # a bill category's code); the row is then checked by F-04's rules for its master.
    values: Callable[[RunContext, str], dict[str, Any]] | None = None
    # The value an old value that matches nothing maps to, when it is not created (for example
    # "Other" for referral sources).
    fallback: str | None = None


def normalise(value: Any) -> str:
    return "" if value is None else " ".join(str(value).split()).casefold()


def _display(value: Any) -> str:
    return "" if value is None else " ".join(str(value).split())


def _master(model: Any) -> MasterDef | None:
    return next((mdef for mdef in MASTERS.values() if mdef.model is model), None)


def _locked_names(model: Any) -> dict[str, str]:
    """Normalised default name -> system code of the model's locked values (F-04 catalogue)."""
    mdef = _master(model)
    return {normalise(name): code for code, name in mdef.system_values} if mdef is not None else {}


def _names(ctx: RunContext, model: Any) -> dict[str, int]:
    """Normalised name -> id of every value of the organisation, locked values also by their
    default name."""
    columns = [model.id, model.name]
    if hasattr(model, "system_code"):
        columns.append(model.system_code)
    rows = ctx.db.execute(select(*columns).where(model.organisation_id == ctx.organisation_id)).all()
    names: dict[str, int] = {}
    by_code = {code: key for key, code in _locked_names(model).items()}
    for row in rows:
        row_id, name = row[0], row[1]
        system_code = row[2] if len(row) > 2 else None
        names.setdefault(normalise(name), row_id)
        if system_code in by_code:
            names.setdefault(by_code[system_code], row_id)
    return names


def check_readable(table: str, *columns: str) -> None:
    """Stop the run before a distinct read of a column without a readable disposition (a secret
    column, or one the registry does not list; review #38 F2)."""
    for column in columns:
        if not colreg.readable(table, column):
            raise RunStopped(
                f"Column {table}.{column} has no readable disposition in the column registry, "
                "so its values are not read."
            )


def read_distinct(ctx: RunContext, table: str, column: str) -> list[tuple[Any, int]]:
    """The distinct values of one column with their counts, once the column is checked."""
    check_readable(table, column)
    return ctx.reader.distinct(table, column)


def _collect(ctx: RunContext, kind: ValueMapKind) -> dict[str, tuple[str, int, str]]:
    """Normalised value -> (display text, rows carrying it, first source), from distinct reads."""
    present = {t.lower() for t in ctx.reader.tables()}
    variants: dict[str, list[tuple[int, bool, str]]] = {}
    totals: dict[str, int] = {}
    sources: dict[str, str] = {}
    found: list[tuple[Any, int, str]] = []
    for table, column in kind.sources:
        if table.lower() not in present:
            continue
        if column.lower() not in {c.lower() for c in ctx.reader.columns(table)}:
            # The column is drafted from A.1 and A.2 (tech spec #36 EXT-36-3): listed, not a stop.
            ctx.issue(table, None, "value_map_column_missing", field=column)
            continue
        found += [(value, count, f"{table}.{column}") for value, count in read_distinct(ctx, table, column)]
    if kind.extra is not None:
        found += kind.extra(ctx)  # noqa: S610 a ValueMapKind field, not Django
    for value, count, source in found:
        key = normalise(value)
        if kind.include is not None and not kind.include(key):
            continue
        text = "" if value is None else str(value)
        variants.setdefault(key, []).append((count, text == text.strip(), _display(value)))
        totals[key] = totals.get(key, 0) + count
        sources.setdefault(key, source)
    # The display text: the most frequent spelling, then one without surrounding spaces.
    return {key: (max(spellings)[2], totals[key], sources[key]) for key, spellings in variants.items()}


def build_value_map(ctx: RunContext, kind: ValueMapKind) -> dict[str, int]:
    """Collect, propose and store the value map of ``kind``; returns its counts."""
    db, model = ctx.db, kind.target_model
    names = kind.candidates(ctx) if kind.candidates is not None else _names(ctx, model)
    found = _collect(ctx, kind)
    counts: dict[str, int] = {"values": len(found)}

    def tally(what: str) -> None:
        counts[what] = counts.get(what, 0) + 1

    for key, (display, row_count, source) in sorted(found.items()):
        row = db.scalar(
            select(MigrationValueMap).where(
                MigrationValueMap.organisation_id == ctx.organisation_id,
                MigrationValueMap.kind == kind.code,
                MigrationValueMap.old_value_key == key,
            )
        )
        if row is not None and row.reviewed_at is not None:
            row.row_count = row_count
            tally("unchanged")
            continue
        target_id, not_a_value, proposed_by = _propose(ctx, kind, key, display, names, source)
        if row is None:
            db.add(
                MigrationValueMap(
                    organisation_id=ctx.organisation_id,
                    kind=kind.code,
                    source=source,
                    old_value=display,
                    old_value_key=key,
                    row_count=row_count,
                    target_table=model.__tablename__,
                    target_id=target_id,
                    not_a_value=not_a_value,
                    proposed_by=proposed_by,
                )
            )
            tally({"rule": "proposed", "created": "created", "none": "unmapped"}[proposed_by])
            ctx.masters_changed = True
        elif (row.target_id, row.not_a_value) != (target_id, not_a_value):
            row.target_id, row.not_a_value, row.proposed_by = target_id, not_a_value, proposed_by
            row.row_count = row_count
            tally("updated")
            ctx.masters_changed = True
        else:
            row.row_count = row_count
            tally("unchanged")
    db.flush()
    ctx.counts.setdefault("value_maps", {})[kind.code] = counts
    return counts


def _propose(
    ctx: RunContext, kind: ValueMapKind, key: str, display: str, names: dict[str, int], source: str
) -> tuple[int | None, bool, str]:
    if key in kind.not_a_value:
        return None, True, "rule"
    if key == "" and kind.empty_as:
        key, display = normalise(kind.empty_as), kind.empty_as
    if key in names:
        return names[key], False, "rule"
    if kind.fallback is not None and normalise(kind.fallback) in names:
        return names[normalise(kind.fallback)], False, "rule"
    if not kind.create_missing or not display or len(display) > NAME_LEN:
        return None, False, "none"
    record = _create(ctx, kind, display, source)
    if record is None:
        return None, False, "none"
    names[key] = record.id
    return record.id, False, "created"


def _create(ctx: RunContext, kind: ValueMapKind, display: str, source: str) -> Any:
    """A new master value from an old value, checked by F-04's rules for its master (review #38
    F7); None, listed, when it breaks one."""
    model, mdef = kind.target_model, _master(kind.target_model)
    if mdef is None:
        raise ValueError(f"Value-map kind {kind.code} creates values of a model with no master.")
    actor = Actor(user_id=ctx.operator_id, organisation_id=ctx.organisation_id, all_branches=True)
    data: dict[str, Any] = {"name": display, **(kind.values(ctx, display) if kind.values is not None else {})}
    if mdef.prepare is not None:
        mdef.prepare(ctx.db, actor, data)
    cleaned, errors = validate_row(
        ctx.db, actor, mdef, data, current=None, masters=MASTERS, allow_inactive_refs=True
    )
    if errors:
        for error in errors:
            ctx.issue(
                source.split(".")[0], None, error.code, field=error.field, target_table=model.__tablename__
            )
        return None
    record = model(organisation_id=ctx.organisation_id, **cleaned)
    record.is_active = True
    ctx.db.add(record)
    ctx.db.flush()
    if mdef.on_activate is not None:
        mdef.on_activate(ctx.db, record)
    return record


def resolve_value(ctx: RunContext, kind: str, old_value: Any) -> int | None:
    """The master value an old value maps to; None for "not a value" or an unmapped value."""
    row = ctx.db.scalar(
        select(MigrationValueMap).where(
            MigrationValueMap.organisation_id == ctx.organisation_id,
            MigrationValueMap.kind == kind,
            MigrationValueMap.old_value_key == normalise(old_value),
        )
    )
    if row is None or row.not_a_value:
        return None
    return row.target_id
