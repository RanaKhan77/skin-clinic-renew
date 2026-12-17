""" "Used in" (F-04-T1; PRD #25 req. 1; tech spec #25 §Architecture).

The rows that use a master value are found from the foreign keys that point at the master's table,
read from the model metadata, so the tables of later features are counted as soon as they exist.
"""

from collections import defaultdict
from collections.abc import Sequence
from typing import Any

from sqlalchemy import Column, MetaData, func, select
from sqlalchemy.orm import Session

from app.models.base import Base

METADATA: list[MetaData] = [Base.metadata]


def referencing_columns(table_name: str) -> list[Column[Any]]:
    """Every column whose foreign key points at ``<table_name>.id``."""
    found: dict[tuple[str, str], Column[Any]] = {}
    target = f"{table_name}.id"
    for metadata in METADATA:
        for table in metadata.tables.values():
            for fk in table.foreign_keys:
                if fk.target_fullname == target:
                    found.setdefault((table.name, fk.parent.name), fk.parent)
    return [found[k] for k in sorted(found)]


def used_in(db: Session, table_name: str, ids: Sequence[int]) -> dict[int, list[dict[str, Any]]]:
    """Per id, the number of referencing rows per table (one grouped query per column)."""
    counts: dict[int, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    if ids:
        for column in referencing_columns(table_name):
            query = select(column, func.count()).where(column.in_(ids)).group_by(column)
            for value, count in db.execute(query):
                counts[value][column.table.name] += count
    return {i: [{"table": t, "count": n} for t, n in sorted(counts[i].items())] for i in ids}
