"""The migration run engine (F-05-T03, T08; PRD #36 req. 2, 3, 4, 6, 11; tech spec #36 §Architecture).

One run, one organisation, one transaction:

1. the operator must be an active user of the organisation holding ``migration.manage``;
2. one run per organisation at a time (a PostgreSQL advisory lock on its own connection);
3. the ``migration_run`` row is created and committed with status ``running``;
4. the source is opened and must be read-only for this login;
5. the table inventory (A.4) and the column dispositions are checked: a stop here happens before
   anything is loaded;
6. inside one savepoint, the sections run in A.1 order (``SECTIONS``; T2 and T3 add the loaders);
7. a dry run rolls the savepoint back; a trial or final run keeps it;
8. the run row gets its status, counts and issues, a changing run clears the master review's
   sign-off, the run is audited by event, and everything is committed.

Any stop or error rolls the savepoint back and leaves only the run record. Counts, issues, stop
reasons and log lines hold table and column names, legacy keys, new record ids and rule codes only
(REQ-MIG-110): a database error is reduced to its class, SQLSTATE and constraint name (``scrub``),
because the database's text can quote values.

The contract later loaders (T2, T3, F-22) use: ``RunContext``, ``Section``, ``upsert_by_legacy``,
``adopt``, ``ensure_legacy_master``, ``archive_row`` and ``resolve``.
"""

import base64
import hashlib
import json
import logging
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time
from decimal import Decimal
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.request_context import Actor
from app.modules.access.models import AppUser
from app.modules.audit.service import record_event
from app.modules.auth.deps import load_permissions
from app.modules.migration import columns as colreg
from app.modules.migration.inventory import check_inventory, entry
from app.modules.migration.models import (
    RUN_KINDS,
    LegacyRecord,
    MasterReviewSignoff,
    MigrationMap,
    MigrationRun,
)
from app.modules.migration.source import SourceReader, SourceUnavailable

log = logging.getLogger("app.migration")

LEGACY_SOURCE = "medica360"
# First key of the two-key advisory lock (the second is the organisation id): "MI".
LOCK_NAMESPACE = 0x4D49
RUN_PERMISSION = "migration.manage"
STOP_REASON_LEN = 300


class RunRefused(Exception):
    """The run did not start: no run record is written. The message holds no data values."""


class RunStopped(Exception):
    """A check stopped the run. The message names tables, columns and counts only."""


@dataclass
class RunContext:
    """What a section works with. Counts and issues are kept in memory and stored on the run."""

    db: Session
    run: MigrationRun
    reader: SourceReader
    organisation_id: int
    operator_id: int
    kind: str
    tables: list[str] = field(default_factory=list)
    counts: dict[str, dict[str, dict[str, int]]] = field(
        default_factory=lambda: {"tables": {}, "value_maps": {}}
    )
    issues: list[dict[str, Any]] = field(default_factory=list)
    masters_changed: bool = False

    @property
    def include_secrets(self) -> bool:
        """Only the final run may select a ``secret`` column (and hashes it as it is read)."""
        return self.kind == "final"

    def count(self, key: str, what: str, n: int = 1, *, group: str = "tables") -> None:
        bucket = self.counts.setdefault(group, {}).setdefault(key, {})
        bucket[what] = bucket.get(what, 0) + n

    def issue(
        self,
        table: str,
        legacy_id: Any,
        rule: str,
        *,
        field: str | None = None,
        target_table: str | None = None,
        target_id: int | None = None,
    ) -> None:
        self.issues.append(
            {
                "table": table,
                "legacy_id": None if legacy_id is None else str(legacy_id),
                "target_table": target_table,
                "target_id": target_id,
                "rule": rule,
                "field": field,
            }
        )
        self.count(table, "issues")

    def read(self, table: str) -> Iterator[dict[str, Any]]:
        """The rows of a source table with every column that has a disposition, never a secret."""
        cols = colreg.selectable(table, self.reader.columns(table))
        yield from self.reader.rows(table, cols)


@dataclass(frozen=True)
class Section:
    name: str
    load: Callable[[RunContext], None]


# --- Writing ------------------------------------------------------------------------------------


def _key(legacy_id: Any) -> str:
    key = str(legacy_id).strip()
    if not key or len(key) > 64:
        raise RunStopped("A legacy key is empty or longer than 64 characters.")
    return key


def _map_row(db: Session, organisation_id: int, legacy_table: str, key: str, target_table: str) -> Any:
    return db.scalar(
        select(MigrationMap).where(
            MigrationMap.organisation_id == organisation_id,
            MigrationMap.legacy_source == LEGACY_SOURCE,
            MigrationMap.legacy_table == legacy_table,
            MigrationMap.legacy_key == key,
            MigrationMap.target_table == target_table,
        )
    )


def resolve_in(
    db: Session, organisation_id: int, legacy_table: str, legacy_id: Any, target_table: str
) -> int | None:
    """The id of the record a source row became, from ``migration_map``."""
    found = _map_row(db, organisation_id, legacy_table, str(legacy_id).strip(), target_table)
    return int(found.target_id) if found is not None else None


def resolve(ctx: RunContext, legacy_table: str, legacy_id: Any, target_table: str) -> int | None:
    return resolve_in(ctx.db, ctx.organisation_id, legacy_table, legacy_id, target_table)


def upsert_by_legacy(
    ctx: RunContext, model: Any, legacy_table: str, legacy_id: Any, values: dict[str, Any]
) -> tuple[Any, str]:
    """Find the record a source row became through ``migration_map`` and update the fields in
    ``values`` (only those: fields the clinic added are never overwritten), or insert it with the
    legacy trace and map it. Returns the record and ``added``, ``updated`` or ``unchanged``."""
    db = ctx.db
    key = _key(legacy_id)
    target_table = model.__tablename__
    found = _map_row(db, ctx.organisation_id, legacy_table, key, target_table)
    if found is not None:
        record = db.get(model, found.target_id)
        if record is None or getattr(record, "organisation_id", ctx.organisation_id) != ctx.organisation_id:
            raise RunStopped(f"migration_map points to a missing {target_table} record {found.target_id}.")
        changed = [name for name, value in values.items() if getattr(record, name) != value]
        for name in changed:
            setattr(record, name, values[name])
        found.last_run_id = ctx.run.id
        outcome = "updated" if changed else "unchanged"
    else:
        extra = {"organisation_id": ctx.organisation_id} if hasattr(model, "organisation_id") else {}
        record = model(
            **extra, **values, legacy_source=LEGACY_SOURCE, legacy_table=legacy_table, legacy_id=key
        )
        db.add(record)
        db.flush()
        db.add(
            MigrationMap(
                organisation_id=ctx.organisation_id,
                legacy_source=LEGACY_SOURCE,
                legacy_table=legacy_table,
                legacy_key=key,
                target_table=target_table,
                target_id=record.id,
                first_run_id=ctx.run.id,
                last_run_id=ctx.run.id,
            )
        )
        outcome = "added"
    db.flush()
    if outcome != "unchanged":
        ctx.masters_changed = True
    ctx.count(legacy_table, outcome)
    return record, outcome


def adopt(ctx: RunContext, record: Any, legacy_table: str, legacy_id: Any) -> None:
    """Map an existing record, matched by a rule of its own (the run's organisation, a branch by its
    code), to a source row, so ``upsert_by_legacy`` then finds and updates it instead of adding
    one. Its legacy trace is set when it has none."""
    key = _key(legacy_id)
    target_table = record.__tablename__
    if _map_row(ctx.db, ctx.organisation_id, legacy_table, key, target_table) is not None:
        return
    if getattr(record, "legacy_id", None) is None:
        record.legacy_source, record.legacy_table, record.legacy_id = LEGACY_SOURCE, legacy_table, key
    ctx.db.add(
        MigrationMap(
            organisation_id=ctx.organisation_id,
            legacy_source=LEGACY_SOURCE,
            legacy_table=legacy_table,
            legacy_key=key,
            target_table=target_table,
            target_id=record.id,
            first_run_id=ctx.run.id,
            last_run_id=ctx.run.id,
        )
    )
    ctx.db.flush()
    ctx.masters_changed = True
    ctx.count(legacy_table, "matched")


def ensure_legacy_master(
    ctx: RunContext, model: Any, legacy_table: str, code: Any, values: dict[str, Any]
) -> Any:
    """The master a source code points to; when it is missing, an inactive legacy master built from
    what the referencing row holds (REQ-MIG-106), listed as an issue. Never updated afterwards."""
    existing = resolve(ctx, legacy_table, code, model.__tablename__)
    if existing is not None:
        return ctx.db.get(model, existing)
    record, _ = upsert_by_legacy(ctx, model, legacy_table, code, {**values, "is_active": False})
    ctx.issue(
        legacy_table,
        code,
        "legacy_master_created",
        target_table=model.__tablename__,
        target_id=record.id,
    )
    return record


def _json_value(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, (Decimal, float)):
        return str(value)
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray, memoryview)):
        return base64.b64encode(bytes(value)).decode("ascii")
    return str(value)


def archive_row(ctx: RunContext, table: str, legacy_id: Any, row: dict[str, Any]) -> str:
    """Keep a source row whole in ``legacy_record``, without its secret columns (REQ-MIG-112).
    A repeat finds it by legacy key and updates it only when the row changed."""
    key = _key(legacy_id)
    known = colreg.dispositions(table)
    data = {
        name: _json_value(value)
        for name, value in row.items()
        if not (name.lower() in known and known[name.lower()].kind == "secret")
    }
    record = ctx.db.scalar(
        select(LegacyRecord).where(
            LegacyRecord.legacy_source == LEGACY_SOURCE,
            LegacyRecord.legacy_table == table,
            LegacyRecord.legacy_id == key,
        )
    )
    if record is None:
        ctx.db.add(
            LegacyRecord(
                organisation_id=ctx.organisation_id,
                legacy_source=LEGACY_SOURCE,
                legacy_table=table,
                legacy_id=key,
                run_id=ctx.run.id,
                data=data,
            )
        )
        outcome = "archived"
    elif record.organisation_id != ctx.organisation_id:
        raise RunStopped(f"{table} row {key} is archived for another organisation.")
    elif record.data != data:
        record.data, record.run_id = data, ctx.run.id
        outcome = "archived_updated"
    else:
        outcome = "archived_unchanged"
    ctx.count(table, outcome)
    return outcome


CONTENT_KEY_LEN = 16  # hex digits of the content digest that keys a row without a usable key


def _content_key(row: dict[str, Any]) -> str:
    """A digest of a row's content: the same row gets the same key whatever order it is read in."""
    material = json.dumps({k.lower(): _json_value(v) for k, v in row.items()}, sort_keys=True)
    return hashlib.sha256(material.encode()).hexdigest()[:CONTENT_KEY_LEN]


def archive_tables(ctx: RunContext) -> None:
    """Archive every row of every A.1 table the run reads (secret columns never selected).

    A row without a key is archived as ``#<digest of its content>`` and every row of a key that
    appears more than once as ``<key>#<digest>``, each listed, so a repeat run finds them again
    whatever order the source returns them in (SQL Server does not guarantee the order of an
    unordered read; review #38 F3). Two identical rows are told apart by a counter."""
    for source_table in ctx.tables:
        known = entry(source_table)
        table = known.name if known else source_table
        key_cols = [k.lower() for k in colreg.key_columns(table)]
        rows: list[tuple[str | None, dict[str, Any]]] = []
        for row in ctx.read(source_table):  # A.1 masters: small enough to hold for one table
            ctx.count(table, "read")
            lower = {k.lower(): v for k, v in row.items()}
            parts = [lower.get(k) for k in key_cols]
            usable = key_cols and all(p is not None and str(p).strip() != "" for p in parts)
            rows.append(("|".join(str(p).strip() for p in parts) if usable else None, row))
        repeated = Counter(key for key, _ in rows if key is not None)
        used: set[str] = set()
        for natural, row in sorted(rows, key=lambda item: (item[0] or "", _content_key(item[1]))):
            if natural is not None and repeated[natural] == 1:
                key = natural
            else:
                prefix = "" if natural is None else natural[: 64 - CONTENT_KEY_LEN - 4]
                key = base = f"{prefix}#{_content_key(row)}"
                n = 1
                while key in used:
                    n += 1
                    key = f"{base}~{n}"
                ctx.issue(table, key, "missing_legacy_key" if natural is None else "duplicate_legacy_key")
            used.add(key)
            archive_row(ctx, table, key, row)
        ctx.db.flush()


# The engine's own section: every row read is archived first. The full load order, with the loaders
# of each A.1 section after it, is ``loaders.LOAD_ORDER`` (the default of ``run_migration``).
SECTIONS: list[Section] = [Section("archive", archive_tables)]


# --- The run ------------------------------------------------------------------------------------


def scrub(exc: BaseException) -> str:
    """An error as class, SQLSTATE and constraint name: never the database's or driver's text."""
    orig = getattr(exc, "orig", None)
    if orig is None:
        return f"Unexpected error {type(exc).__name__}."
    parts = [f"Database error {type(orig).__name__}"]
    sqlstate = getattr(orig, "sqlstate", None)
    if sqlstate:
        parts.append(f"(SQLSTATE {sqlstate})")
    constraint = getattr(getattr(orig, "diag", None), "constraint_name", None)
    if constraint:
        parts.append(f"on constraint {constraint}")
    return " ".join(parts) + "."


def operator_permissions(db: Session, organisation_id: int, operator_id: int) -> frozenset[str]:
    """The permissions of an active, unblocked user of the organisation; empty otherwise."""
    user = db.get(AppUser, operator_id)
    if (
        user is None
        or user.organisation_id != organisation_id
        or not user.is_active
        or user.is_blocked
        or user.is_system
    ):
        return frozenset()
    return load_permissions(db, user.id)


def _clear_signoff(db: Session, run: MigrationRun, now: datetime) -> None:
    for signoff in db.scalars(
        select(MasterReviewSignoff).where(
            MasterReviewSignoff.organisation_id == run.organisation_id,
            MasterReviewSignoff.is_active.is_(True),
        )
    ):
        signoff.is_active = False
        signoff.cleared_at = now
        signoff.cleared_by_run_id = run.id


def _mark_interrupted(db: Session, run: MigrationRun) -> None:
    """An earlier run of the organisation still ``running`` did not finish (the process was killed
    or interrupted after its run row was committed): the advisory lock this run holds proves that
    no run is in progress. It is marked failed with the reason, so it never stays running
    (review #38 F5)."""
    now = datetime.now(UTC)
    for earlier in db.scalars(
        select(MigrationRun).where(
            MigrationRun.organisation_id == run.organisation_id,
            MigrationRun.status == "running",
            MigrationRun.id != run.id,
        )
    ):
        earlier.status = "failed"
        earlier.finished_at = now
        earlier.stop_reason = (
            f"Interrupted: the run did not finish; found still running when run {run.id} started."
        )[:STOP_REASON_LEN]
        log.warning("migration run %s did not finish; marked failed by run %s", earlier.id, run.id)


def run_migration(
    db: Session,
    *,
    organisation_id: int,
    operator_id: int,
    kind: str,
    reader_factory: Callable[[], SourceReader],
    source_label: str | None = None,
    sections: Sequence[Section] | None = None,
) -> MigrationRun:
    """Run one migration (see the module notes). Raises ``RunRefused`` before a run record exists;
    every later stop or error is recorded on the returned run."""
    if kind not in RUN_KINDS:
        raise RunRefused("Unknown run kind.")
    permissions = operator_permissions(db, organisation_id, operator_id)
    if RUN_PERMISSION not in permissions:
        raise RunRefused("The operator must be an active user of the organisation holding migration.manage.")
    if sections is None:
        from app.modules.migration.loaders import LOAD_ORDER

        sections = LOAD_ORDER
    chosen = sections

    # The lock is held on a connection of its own, so the run's commits do not release it.
    lock = db.get_bind().engine.connect()
    try:
        params = {"ns": LOCK_NAMESPACE, "org": organisation_id}
        if not lock.execute(text("SELECT pg_try_advisory_lock(:ns, :org)"), params).scalar():
            raise RunRefused("Another migration run for this organisation is in progress.")
        try:
            return _run_locked(
                db, organisation_id, operator_id, permissions, kind, reader_factory, source_label, chosen
            )
        finally:
            lock.execute(text("SELECT pg_advisory_unlock(:ns, :org)"), params)
    finally:
        lock.close()


def _run_locked(
    db: Session,
    organisation_id: int,
    operator_id: int,
    permissions: frozenset[str],
    kind: str,
    reader_factory: Callable[[], SourceReader],
    source_label: str | None,
    sections: Sequence[Section],
) -> MigrationRun:
    previous_actor = db.info.get("actor")
    db.info["actor"] = Actor(
        user_id=operator_id, organisation_id=organisation_id, all_branches=True, permissions=permissions
    )
    try:
        run = MigrationRun(
            organisation_id=organisation_id,
            operator_id=operator_id,
            kind=kind,
            status="running",
            source_label=source_label,
            started_at=datetime.now(UTC),
        )
        db.add(run)
        db.flush()
        _mark_interrupted(db, run)
        db.commit()
        log.info("migration run %s started: kind %s, organisation %s", run.id, kind, organisation_id)

        ctx: RunContext | None = None
        reader: SourceReader | None = None
        status, reason = "failed", None
        try:
            try:
                reader = reader_factory()
            except SourceUnavailable as exc:
                raise RunStopped(str(exc)) from None
            if not reader.check_read_only():
                because = f" ({reader.refusal})" if reader.refusal else ""
                raise RunStopped(
                    f"The source is writable by this login{because}: set the copy READ_ONLY or use "
                    "a login with read permission only."
                )
            found = check_inventory(reader)
            run.inventory = found.as_json()
            if found.stop_reason:
                raise RunStopped(found.stop_reason)
            tables = found.tables_to_read()
            column_stop = colreg.check_columns(reader, tables)
            if column_stop:
                raise RunStopped(column_stop)
            ctx = RunContext(db, run, reader, organisation_id, operator_id, kind, tables=tables)
            savepoint = db.begin_nested()
            try:
                for section in sections:
                    section.load(ctx)
                db.flush()
            except BaseException:
                savepoint.rollback()
                raise
            if kind == "dry":
                savepoint.rollback()
                status = "rolled_back"
            else:
                savepoint.commit()
                status = "succeeded"
        except RunStopped as exc:
            status, reason = "stopped", str(exc)
        except Exception as exc:  # recorded and logged by class and constraint only
            status, reason = "failed", scrub(exc)
            log.error("migration run %s failed: %s", run.id, reason)
        finally:
            if reader is not None:
                reader.close()

        now = datetime.now(UTC)
        changed = bool(ctx and ctx.masters_changed and status == "succeeded")
        run.status = status
        run.finished_at = now
        run.stop_reason = reason[:STOP_REASON_LEN] if reason else None
        # A stopped or failed run kept nothing: the counts of the work its savepoint rolled back are
        # not reported, so the report never reads as if rows were loaded (review #38 F4). A dry run
        # keeps them: what it would have done is its purpose.
        kept = ctx is not None and status in ("succeeded", "rolled_back")
        run.counts = ctx.counts if ctx is not None and kept else {"tables": {}, "value_maps": {}}
        run.issues = ctx.issues if ctx else []
        run.masters_changed = changed
        if changed:
            _clear_signoff(db, run, now)
        record_event(
            db,
            "migration.run",
            organisation_id=organisation_id,
            user_id=operator_id,
            table_name="migration_run",
            record_id=run.id,
            description=f"Migration run ({kind}): {status}",
            after={
                "kind": kind,
                "status": status,
                "tables": len(run.counts.get("tables", {})),
                "issues": len(run.issues),
                "masters_changed": changed,
            },
        )
        db.commit()
        log.info("migration run %s finished: %s", run.id, status)
        return run
    finally:
        if previous_actor is None:
            db.info.pop("actor", None)
        else:
            db.info["actor"] = previous_actor
