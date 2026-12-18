"""Backup, restore and restore check of the database and the private file storage.

F-01-T09 (part a: backup, PRD req. 12; part b: restore and restore check, PRD req. 13); REQ-NFR-009.

A backup writes one dated set, BACKUP_DIR/<UTC yyyymmdd-hhmmss>/, first as <name>.partial and
renamed only when complete:

    database.dump    pg_dump --format=custom --no-owner --no-privileges
    files/           a copy of FILE_STORAGE_DIR
    manifest.json    what the set holds (format_version 1; read by restore and restore-check)

The dump and the manifest describe one snapshot: one connection opens a REPEATABLE READ, READ ONLY
transaction, exports its snapshot, reads every table's row count and the Alembic revision inside it,
and pg_dump runs with --snapshot while the transaction stays open. Writes are not paused. The file
entries are taken from the copied files themselves.

After a complete set, sets beyond the setting backup.keep_sets are removed oldest first, and
.partial folders older than one day are removed. Nothing here prints or stores row contents: only
counts and checksums (inv#7, inv#8).

Restore writes a set into an empty database and an empty or absent folder only, and never into the
configured application database (inv#5). Restore check restores the latest (or a given) set into a
scratch database <database>_restore_check and a temporary folder, compares them with the manifest,
writes restore-check.json into the set, and drops both in every outcome.

TEMPORARY BRIDGE (until F-23): the file storage is read directly as a local folder; the
object-storage driver will be backed up by its provider.
"""

import hashlib
import json
import os
import re
import shutil
import socket
import subprocess  # noqa: S404 - runs the PostgreSQL client programs with fixed arguments
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, Engine, create_engine, make_url, text
from sqlalchemy.engine import URL
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.db import _normalise
from app.modules.settings.service import get_setting

FORMAT_VERSION = 1
APPLICATION_NAME = "renew-backup"
SET_FORMAT = "%Y%m%d-%H%M%S"
SET_NAME = re.compile(r"^\d{8}-\d{6}$")
PARTIAL_SUFFIX = ".partial"
PARTIAL_MAX_AGE = timedelta(days=1)
DUMP_NAME = "database.dump"
FILES_DIR = "files"
MANIFEST_NAME = "manifest.json"
RESTORE_CHECK_NAME = "restore-check.json"
SCRATCH_SUFFIX = "_restore_check"
MAX_IDENTIFIER = 63  # PostgreSQL truncates longer names
DEFAULT_PORT = 5432
_LOOPBACK = {"", "localhost", "127.0.0.1", "::1"}

# Any relation (table, view, sequence, ...) outside the system schemas makes a database not empty.
_USER_RELATIONS_SQL = text(
    "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
    "WHERE n.nspname NOT IN ('pg_catalog', 'information_schema') AND n.nspname NOT LIKE 'pg\\_%'"
)
_SERVER_IDENTITY_SQL = text(
    "SELECT current_database(), pg_postmaster_start_time()::text, "
    "(SELECT oid FROM pg_database WHERE datname = current_database())::text"
)

_TABLES_SQL = text(
    "SELECT n.nspname, c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
    "WHERE c.relkind = 'r' AND n.nspname NOT IN ('pg_catalog', 'information_schema') "
    "AND n.nspname NOT LIKE 'pg\\_%' ORDER BY 1, 2"
)


class BackupError(RuntimeError):
    """The backup did not complete; no complete set was written by this run."""


@dataclass
class BackupResult:
    path: Path
    manifest: dict[str, Any]
    removed_sets: list[Path] = field(default_factory=list)
    removed_partials: list[Path] = field(default_factory=list)


def pg_program(name: str, pg_bin_dir: str) -> str:
    """Full path of a PostgreSQL client program, from PG_BIN_DIR or (when empty) PATH."""
    found = shutil.which(name, path=pg_bin_dir) if pg_bin_dir else shutil.which(name)
    if not found:
        raise BackupError(f"{name} not found in {pg_bin_dir or 'PATH'}; set PG_BIN_DIR")
    return found


def libpq_target(database_uri: str) -> tuple[str, dict[str, str]]:
    """A libpq connection address without the password, and the environment that carries it."""
    url = make_url(_normalise(database_uri))
    env = dict(os.environ)
    if url.password is not None:
        env["PGPASSWORD"] = str(url.password)
    plain = url.set(drivername="postgresql", password=None)
    return plain.render_as_string(hide_password=False), env


def pg_dump_command(pg_dump: str, conninfo: str, snapshot: str, output: Path) -> list[str]:
    return [
        pg_dump,
        "--format=custom",
        "--no-owner",
        "--no-privileges",
        f"--snapshot={snapshot}",
        f"--file={output}",
        f"--dbname={conninfo}",
    ]


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _run(cmd: list[str], env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, env=env, capture_output=True, text=True, check=False)  # noqa: S603


def _table_counts(conn: Connection) -> dict[str, int]:
    quote = conn.dialect.identifier_preparer.quote
    counts: dict[str, int] = {}
    for schema, table in conn.execute(_TABLES_SQL).all():
        name = table if schema == "public" else f"{schema}.{table}"
        sql = f"SELECT count(*) FROM {quote(schema)}.{quote(table)}"  # noqa: S608 - quoted catalogue names
        counts[name] = int(conn.execute(text(sql)).scalar_one())
    return counts


def _alembic_revision(conn: Connection) -> str | None:
    if conn.execute(text("SELECT to_regclass('public.alembic_version')")).scalar_one() is None:
        return None
    revisions = sorted(conn.execute(text("SELECT version_num FROM alembic_version")).scalars())
    return ",".join(revisions) or None


def _dump_in_one_snapshot(
    database_uri: str,
    pg_dump: str,
    output: Path,
    after_snapshot: Callable[[], None] | None,
) -> dict[str, Any]:
    """Run pg_dump on an exported snapshot and read the manifest's database facts inside it."""
    conninfo, env = libpq_target(database_uri)
    engine = create_engine(
        _normalise(database_uri),
        poolclass=NullPool,  # the connection really closes when the backup ends
        connect_args={"options": "-c timezone=UTC", "application_name": APPLICATION_NAME},
        hide_parameters=True,
    )
    try:
        with engine.connect() as conn:
            conn.execution_options(isolation_level="REPEATABLE READ", postgresql_readonly=True)
            trans = conn.begin()
            try:
                snapshot = str(conn.execute(text("SELECT pg_export_snapshot()")).scalar_one())
                isolation = conn.execute(text("SHOW transaction_isolation")).scalar_one()
                read_only = conn.execute(text("SHOW transaction_read_only")).scalar_one()
                if isolation != "repeatable read" or read_only != "on":
                    raise BackupError(f"snapshot transaction is {isolation}, read only {read_only}")
                if after_snapshot is not None:
                    after_snapshot()
                facts: dict[str, Any] = {
                    "database": conn.execute(text("SELECT current_database()")).scalar_one(),
                    "server_version": conn.execute(text("SHOW server_version")).scalar_one(),
                    "alembic_revision": _alembic_revision(conn),
                    "tables": _table_counts(conn),
                }
                done = _run(pg_dump_command(pg_dump, conninfo, snapshot, output), env)
                if done.returncode != 0:
                    detail = (done.stderr or "").strip().splitlines()[-3:]
                    raise BackupError(f"pg_dump exited with code {done.returncode}: {' | '.join(detail)}")
            finally:
                trans.rollback()  # read-only: nothing to commit; closes the snapshot in every outcome
    finally:
        engine.dispose()
    return facts


def _copy_files(source: Path, target: Path) -> list[dict[str, Any]]:
    if source.is_dir():
        shutil.copytree(source, target)
    else:
        target.mkdir()
    entries = [
        {"path": p.relative_to(target).as_posix(), "size": p.stat().st_size, "sha256": sha256_of(p)}
        for p in sorted(target.rglob("*"))
        if p.is_file()
    ]
    return entries


def _set_time(name: str) -> datetime:
    return datetime.strptime(name, SET_FORMAT).replace(tzinfo=UTC)


def apply_retention(
    backup_dir: Path, keep_sets: int, now: datetime, keep: Path | None = None
) -> tuple[list[Path], list[Path]]:
    """Remove complete sets beyond keep_sets (oldest first) and .partial folders older than a day.

    keep, the set this run just completed, is never removed and counts as one of the kept sets,
    even when its name sorts before older sets (a clock that moved backwards).
    """
    if keep_sets < 1:
        raise BackupError(f"backup.keep_sets must be at least 1, not {keep_sets}")
    folders = [p for p in backup_dir.iterdir() if p.is_dir()]
    complete = sorted((p for p in folders if SET_NAME.match(p.name)), key=lambda p: p.name)
    others = [p for p in complete if keep is None or p.name != keep.name]
    slots = keep_sets - (len(complete) - len(others))
    removed_sets = others[: max(0, len(others) - slots)]
    removed_partials = [
        p
        for p in folders
        if p.name.endswith(PARTIAL_SUFFIX)
        and SET_NAME.match(p.name[: -len(PARTIAL_SUFFIX)])
        and now - _set_time(p.name[: -len(PARTIAL_SUFFIX)]) > PARTIAL_MAX_AGE
    ]
    for path in [*removed_sets, *removed_partials]:
        shutil.rmtree(path)
    return removed_sets, sorted(removed_partials)


def run_backup(
    *,
    now: datetime | None = None,
    after_snapshot: Callable[[], None] | None = None,
) -> BackupResult:
    """Write one complete backup set, then apply retention. Raises BackupError on any failure.

    after_snapshot is a test hook, called after the snapshot is exported and before anything is
    read from it or pg_dump starts.
    """
    settings = get_settings()
    when = (now or datetime.now(UTC)).astimezone(UTC).replace(microsecond=0)
    keep_sets = int(get_setting("backup.keep_sets"))
    backup_dir = Path(settings.BACKUP_DIR)
    files_dir = Path(settings.FILE_STORAGE_DIR)
    pg_dump = pg_program("pg_dump", settings.PG_BIN_DIR)

    name = when.strftime(SET_FORMAT)
    final = backup_dir / name
    partial = backup_dir / f"{name}{PARTIAL_SUFFIX}"
    if final.exists() or partial.exists():
        raise BackupError(f"backup set {name} already exists")
    backup_dir.mkdir(parents=True, exist_ok=True)
    partial.mkdir()

    try:
        version = _run([pg_dump, "--version"])
        if version.returncode != 0:
            raise BackupError("pg_dump --version failed")
        dump = partial / DUMP_NAME
        facts = _dump_in_one_snapshot(settings.SQLALCHEMY_DATABASE_URI, pg_dump, dump, after_snapshot)
        file_entries = _copy_files(files_dir, partial / FILES_DIR)
        manifest: dict[str, Any] = {
            "format_version": FORMAT_VERSION,
            "created_at": when.isoformat(),
            "database": facts["database"],
            "server_version": facts["server_version"],
            "pg_dump_version": version.stdout.strip(),
            "alembic_revision": facts["alembic_revision"],
            "dump_sha256": sha256_of(dump),
            "tables": facts["tables"],
            "files": file_entries,
        }
        (partial / MANIFEST_NAME).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        partial.rename(final)
    except BackupError:
        raise
    except Exception as exc:  # any other failure: the .partial folder stays, no set is created
        raise BackupError(f"{type(exc).__name__}: {exc}") from exc

    removed_sets, removed_partials = apply_retention(backup_dir, keep_sets, when, keep=final)
    return BackupResult(final, manifest, removed_sets, removed_partials)


# Restore ---------------------------------------------------------------------------------------


@dataclass
class RestoreResult:
    set_path: Path
    manifest: dict[str, Any]
    files_dir: Path


@dataclass
class RestoreCheckResult:
    set_path: Path
    passed: bool
    problems: list[str]
    report: dict[str, Any]
    report_path: Path
    scratch_database: str
    work_dir: Path


def resolve_set(ref: str | None, backup_dir: Path) -> Path:
    """A set folder from a path or a set name in BACKUP_DIR; with no reference, the latest set."""
    if ref is None:
        sets = (
            sorted(p for p in backup_dir.iterdir() if p.is_dir() and SET_NAME.match(p.name))
            if (backup_dir.is_dir())
            else []
        )
        if not sets:
            raise BackupError(f"no backup set in {backup_dir}")
        return sets[-1]
    named = backup_dir / ref
    path = named if SET_NAME.match(ref) and named.is_dir() else Path(ref)
    if not (path / MANIFEST_NAME).is_file():
        raise BackupError(f"{path} is not a backup set (no {MANIFEST_NAME})")
    return path


def load_manifest(set_path: Path) -> dict[str, Any]:
    try:
        manifest = json.loads((set_path / MANIFEST_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BackupError(f"cannot read {MANIFEST_NAME} of {set_path}: {exc}") from exc
    if not isinstance(manifest, dict):
        raise BackupError(f"{MANIFEST_NAME} of {set_path} is not an object")
    if manifest.get("format_version") != FORMAT_VERSION:
        raise BackupError(
            f"unknown manifest format_version {manifest.get('format_version')!r}; "
            f"this version reads {FORMAT_VERSION}"
        )
    if not isinstance(manifest.get("dump_sha256"), str) or not isinstance(manifest.get("tables"), dict):
        raise BackupError(f"{MANIFEST_NAME} of {set_path} lacks dump_sha256 or tables")
    if not isinstance(manifest.get("files"), list):
        raise BackupError(f"{MANIFEST_NAME} of {set_path} lacks files")
    return manifest


def _host_key(host: str | None) -> frozenset[str]:
    name = (host or "").strip().lower().strip("[]")
    if name in _LOOPBACK:
        return frozenset({"loopback"})
    try:
        addresses = {str(info[4][0]) for info in socket.getaddrinfo(name, None)}
    except OSError:
        return frozenset({name})
    if addresses & {"127.0.0.1", "::1"}:
        return frozenset({"loopback"})
    return frozenset(addresses)


def same_address(first: str, second: str) -> bool:
    """Whether two database addresses name the same database on the same server (host aliases folded)."""
    a, b = make_url(_normalise(first)), make_url(_normalise(second))
    if (a.database or "") != (b.database or ""):
        return False
    if (a.port or DEFAULT_PORT) != (b.port or DEFAULT_PORT):
        return False
    return bool(_host_key(a.host) & _host_key(b.host))


def _engine(database_uri: str | URL, **kwargs: Any) -> Engine:
    uri = database_uri if isinstance(database_uri, URL) else _normalise(database_uri)
    return create_engine(
        uri,
        poolclass=NullPool,
        connect_args={"options": "-c timezone=UTC", "application_name": APPLICATION_NAME},
        hide_parameters=True,
        **kwargs,
    )


def _server_identity(database_uri: str) -> tuple[str, str, str] | None:
    engine = _engine(database_uri)
    try:
        with engine.connect() as conn:
            row = conn.execute(_SERVER_IDENTITY_SQL).one()
            return str(row[0]), str(row[1]), str(row[2])
    except Exception:  # the configured database may be unreachable (a restore after a failure)
        return None
    finally:
        engine.dispose()


def _check_target_database(database_uri: str) -> int:
    """Refuse the configured database and a non-empty one; return the target's server_version_num."""
    configured = get_settings().SQLALCHEMY_DATABASE_URI
    if same_address(database_uri, configured):
        raise BackupError(
            "refused: the target is the configured application database (SQLALCHEMY_DATABASE_URI)"
        )
    engine = _engine(database_uri)
    try:
        with engine.connect() as conn:
            target_identity = tuple(str(v) for v in conn.execute(_SERVER_IDENTITY_SQL).one())
            relations = int(conn.execute(_USER_RELATIONS_SQL).scalar_one())
            version_num = int(conn.execute(text("SHOW server_version_num")).scalar_one())
    except Exception as exc:
        raise BackupError(f"refused: cannot open the target database: {type(exc).__name__}") from exc
    finally:
        engine.dispose()
    if target_identity == _server_identity(configured):
        raise BackupError(
            "refused: the target is the configured application database (same server and database)"
        )
    if relations:
        raise BackupError(f"refused: the target database is not empty ({relations} relations)")
    return version_num


def _check_target_folder(files_dir: Path) -> None:
    if files_dir.exists() and not files_dir.is_dir():
        raise BackupError(f"refused: the target folder {files_dir} is not a folder")
    if files_dir.is_dir() and any(files_dir.iterdir()):
        raise BackupError(f"refused: the target folder {files_dir} is not empty")


def _pg_restore_errors(stderr: str) -> str:
    # Only pg_restore's own lines: they describe the archive, never row contents (inv#8).
    lines = [line.strip() for line in (stderr or "").splitlines() if line.startswith("pg_restore:")]
    return " | ".join(lines[-3:])


def _psql_errors(stderr: str) -> str:
    # psql runs with VERBOSITY=sqlstate: an error is its script line and SQLSTATE only, so no
    # message, DETAIL or CONTEXT can quote row contents (inv#8).
    lines = [line.strip() for line in (stderr or "").splitlines() if "ERROR:" in line or "FATAL:" in line]
    return " | ".join(lines[-3:])


_PREAMBLE = (b"--", b"SET ", b"SELECT pg_catalog.set_config(", b"\\restrict ")
_TRANSACTION_TIMEOUT = b"SET transaction_timeout = 0;"


def _feed_script(source: Any, sink: Any, drop_transaction_timeout: bool) -> None:
    """Copy pg_restore's script to psql. Before the first statement that is not a session setting,
    drop `SET transaction_timeout = 0;` for servers older than 17, which do not know it (pg_restore
    17 and newer always writes it). The preamble is comments, `\\restrict`, SET and set_config
    lines; nothing after it is changed."""
    preamble = True
    for line in iter(source.readline, b""):
        if preamble:
            stripped = line.strip()
            if drop_transaction_timeout and stripped == _TRANSACTION_TIMEOUT:
                continue
            if stripped and not stripped.startswith(_PREAMBLE):
                preamble = False
        sink.write(line)


def _restore_database(
    pg_restore: str, psql: str, dump: Path, database_uri: str, server_version_num: int
) -> None:
    """pg_restore writes the dump as a script and psql runs it in one transaction, stopping at the
    first error. psql commits only at the end of a complete script; if pg_restore fails, psql is
    stopped before its input ends, so a failed restore leaves the target database as it was."""
    conninfo, env = libpq_target(database_uri)
    restore_cmd = [pg_restore, "--no-owner", "--no-privileges", "--exit-on-error", "--file=-", str(dump)]
    psql_cmd = [
        psql,
        "--no-psqlrc",
        "--quiet",
        "--single-transaction",
        "--set=ON_ERROR_STOP=1",
        "--set=VERBOSITY=sqlstate",
        f"--dbname={conninfo}",
    ]
    with tempfile.TemporaryFile() as restore_err, tempfile.TemporaryFile() as psql_err:
        reader = subprocess.Popen(restore_cmd, stdout=subprocess.PIPE, stderr=restore_err, env=env)  # noqa: S603
        writer = subprocess.Popen(  # noqa: S603
            psql_cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=psql_err, env=env
        )
        assert reader.stdout is not None and writer.stdin is not None
        committed = False
        fed = False
        try:
            try:
                _feed_script(reader.stdout, writer.stdin, server_version_num < 170000)
                fed = True
            except OSError:  # psql stopped at an error and closed its input
                fed = False
            if not fed:
                reader.kill()
            reader.stdout.close()
            reader.wait()
            if fed and reader.returncode == 0:
                # Only a complete script reaches end of input, which is when psql commits.
                try:
                    writer.stdin.close()  # flushes the last buffered bytes
                except OSError:  # psql stopped at an error before reading them: not committed
                    pass
                else:
                    committed = writer.wait() == 0
        finally:
            for proc in (reader, writer):
                if proc.poll() is None:
                    proc.kill()  # psql killed before end of input: its transaction is rolled back
                proc.wait()
        restore_err.seek(0)
        psql_err.seek(0)
        restore_text = restore_err.read().decode("utf-8", "replace")
        psql_text = psql_err.read().decode("utf-8", "replace")
    # When psql stopped first (``fed`` false), pg_restore was killed here: its exit code says
    # nothing, and psql's error is the cause.
    if fed and reader.returncode != 0 and not committed:
        raise BackupError(
            f"pg_restore exited with code {reader.returncode}: {_pg_restore_errors(restore_text)}"
        )
    if not committed:
        raise BackupError(f"psql exited with code {writer.returncode}: {_psql_errors(psql_text)}")


def run_restore(set_path: Path, database_uri: str, files_dir: Path) -> RestoreResult:
    """Restore a set into an empty database and an empty or absent folder. Raises BackupError.

    Every refusal happens before anything is written. The database is restored in one
    transaction, so a failed restore leaves the target database as it was, and the files are
    copied only after the database restore has succeeded.
    """
    settings = get_settings()
    manifest = load_manifest(set_path)
    dump = set_path / DUMP_NAME
    if not dump.is_file():
        raise BackupError(f"refused: {dump} is missing")
    if sha256_of(dump) != manifest["dump_sha256"]:
        raise BackupError("refused: the sha256 of database.dump differs from the manifest")
    _check_target_folder(files_dir)
    server_version_num = _check_target_database(database_uri)
    pg_restore = pg_program("pg_restore", settings.PG_BIN_DIR)
    psql = pg_program("psql", settings.PG_BIN_DIR)
    _restore_database(pg_restore, psql, dump, database_uri, server_version_num)

    source = set_path / FILES_DIR
    try:
        files_dir.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(source, files_dir, dirs_exist_ok=True)
    except OSError as exc:
        raise BackupError(f"copying files failed: {type(exc).__name__}: {exc}") from exc
    return RestoreResult(set_path, manifest, files_dir)


# Restore check ---------------------------------------------------------------------------------


def _compare(manifest: dict[str, Any], database_uri: str, files_dir: Path) -> list[str]:
    problems: list[str] = []
    engine = _engine(database_uri)
    try:
        with engine.connect() as conn:
            counts = _table_counts(conn)
            revision = _alembic_revision(conn)
    finally:
        engine.dispose()
    expected_tables: dict[str, Any] = manifest["tables"]
    for name in sorted(set(expected_tables) | set(counts)):
        if name not in counts:
            problems.append(f"table {name}: missing after restore")
        elif name not in expected_tables:
            problems.append(f"table {name}: not in the manifest")
        elif counts[name] != expected_tables[name]:
            problems.append(f"table {name}: {counts[name]} rows restored, manifest {expected_tables[name]}")
    if revision != manifest.get("alembic_revision"):
        problems.append(f"alembic revision {revision}, manifest {manifest.get('alembic_revision')}")

    restored = {p.relative_to(files_dir).as_posix(): p for p in sorted(files_dir.rglob("*")) if p.is_file()}
    expected_files = {str(e.get("path")): e for e in manifest["files"] if isinstance(e, dict)}
    for rel in sorted(set(expected_files) | set(restored)):
        if rel not in restored:
            problems.append(f"file {rel}: missing after restore")
            continue
        if rel not in expected_files:
            problems.append(f"file {rel}: not in the manifest")
            continue
        size = restored[rel].stat().st_size
        if size != expected_files[rel].get("size"):
            problems.append(f"file {rel}: size {size}, manifest {expected_files[rel].get('size')}")
        elif sha256_of(restored[rel]) != expected_files[rel].get("sha256"):
            problems.append(f"file {rel}: sha256 differs from the manifest")
    return problems


def _scratch_name(manifest: dict[str, Any]) -> str:
    database = str(manifest.get("database") or "")
    name = f"{database}{SCRATCH_SUFFIX}"
    if not database or len(name.encode("utf-8")) > MAX_IDENTIFIER:
        raise BackupError(f"cannot name a scratch database for database {database!r}")
    return name


def run_restore_check(set_ref: str | None = None) -> RestoreCheckResult:
    """Restore a set into a scratch database and folder, compare with its manifest, report, clean up.

    Raises BackupError when the check cannot run (no set, unreadable manifest, scratch database
    already exists); a restore or comparison that fails is a failed check, reported and written.
    """
    settings = get_settings()
    set_path = resolve_set(set_ref, Path(settings.BACKUP_DIR))
    manifest = load_manifest(set_path)
    scratch = _scratch_name(manifest)
    configured = make_url(_normalise(settings.SQLALCHEMY_DATABASE_URI))
    scratch_uri = configured.set(database=scratch).render_as_string(hide_password=False)

    admin = _engine(configured, isolation_level="AUTOCOMMIT")
    quoted = admin.dialect.identifier_preparer.quote(scratch)
    created = False
    work_dir = Path(tempfile.mkdtemp(prefix="renew-restore-check-"))
    try:
        with admin.connect() as conn:
            exists = conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": scratch}
            ).first()
            if exists is not None:
                raise BackupError(f"refused: the scratch database {scratch} exists; remove it first")
            conn.execute(text(f"CREATE DATABASE {quoted} TEMPLATE template0"))
            created = True
        try:
            run_restore(set_path, scratch_uri, work_dir / FILES_DIR)
            problems = _compare(manifest, scratch_uri, work_dir / FILES_DIR)
        except BackupError as exc:
            problems = [f"restore failed: {exc}"]
    finally:
        try:
            if created:
                with admin.connect() as conn:
                    conn.execute(text(f"DROP DATABASE IF EXISTS {quoted} WITH (FORCE)"))
        finally:
            admin.dispose()
            shutil.rmtree(work_dir, ignore_errors=True)

    passed = not problems
    report: dict[str, Any] = {
        "format_version": FORMAT_VERSION,
        "checked_at": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "set": set_path.name,
        "database": manifest.get("database"),
        "scratch_database": scratch,
        "alembic_revision": manifest.get("alembic_revision"),
        "result": "pass" if passed else "fail",
        "tables": len(manifest["tables"]),
        "rows": sum(int(v) for v in manifest["tables"].values()),
        "files": len(manifest["files"]),
        "problems": problems,
    }
    report_path = set_path / RESTORE_CHECK_NAME
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return RestoreCheckResult(set_path, passed, problems, report, report_path, scratch, work_dir)
