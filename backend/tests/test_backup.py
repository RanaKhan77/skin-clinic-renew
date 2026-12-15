"""Backup, restore and restore check (F-01-T09; PRD req. 12-13; tech spec Testing 1-9).

pg_dump reads only committed data, so these tests commit invented data from the synthetic generator
through their own session and empty every table again afterwards (the test database holds no
committed rows between tests). PostgreSQL client programs are found through PG_BIN_DIR (empty means
PATH), as in the application.

Restore tests create their own target databases on the test server, named <test database>_t4_<random>,
and drop them again in every outcome; restore-check's scratch database is <test database>_restore_check.
No other database is touched.
"""

import hashlib
import importlib
import json
import re
import tempfile
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType

import pytest
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.core import settings_stub
from app.core.config import get_settings
from app.core.db import _normalise
from app.devdata.synthetic import Synthetic
from app.modules.access.models import UserBranch
from app.modules.org.models import Organisation
from tests.conftest import PASSWORD, TEST_URI

SET_NAME = re.compile(r"^\d{8}-\d{6}$")
T0 = datetime(2026, 12, 1, 2, 0, 0, tzinfo=UTC)
TEST_DB = str(make_url(_normalise(TEST_URI)).database)
SCRATCH_DB = f"{TEST_DB}_restore_check"


def _ops() -> ModuleType:
    # Imported inside the tests so a missing module fails each test, not the collection.
    return importlib.import_module("app.ops.backup")


def _tables(conn) -> list[tuple[str, str]]:
    rows = conn.execute(
        text(
            "SELECT n.nspname, c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE c.relkind = 'r' AND n.nspname NOT IN ('pg_catalog', 'information_schema') "
            "AND n.nspname NOT LIKE 'pg\\_%' ORDER BY 1, 2"
        )
    )
    return [(r[0], r[1]) for r in rows]


def _live_counts(engine) -> dict[str, int]:
    with engine.connect() as conn:
        counts = {}
        for schema, table in _tables(conn):
            name = table if schema == "public" else f"{schema}.{table}"
            sql = f'SELECT count(*) FROM "{schema}"."{table}"'  # noqa: S608 - catalogue names
            counts[name] = conn.execute(text(sql)).scalar_one()
        return counts


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def committed(engine):
    """Invented data committed to the test database; every table emptied again afterwards."""
    with Session(bind=engine, expire_on_commit=False) as s:
        world = Synthetic(s, seed=7).world("BKP", password=PASSWORD, branch_count=2)
        s.commit()
    yield world
    with engine.begin() as conn:
        names = [f'"{sc}"."{t}"' for sc, t in _tables(conn) if t != "alembic_version"]
        conn.execute(text(f"TRUNCATE {', '.join(names)} RESTART IDENTITY CASCADE"))


@pytest.fixture
def stored_files(tmp_path) -> Path:
    root = tmp_path / "storage"
    (root / "1" / "ab").mkdir(parents=True)
    (root / "1" / "ab" / "invented-photo.jpg").write_bytes(b"\xff\xd8 invented image bytes" * 50)
    (root / "2").mkdir()
    (root / "2" / "report.pdf").write_bytes(b"%PDF-1.4 invented report")
    (root / "empty.bin").write_bytes(b"")
    return root


@pytest.fixture
def cli_env(monkeypatch, tmp_path, stored_files):
    backups = tmp_path / "backups"
    monkeypatch.setenv("BACKUP_DIR", str(backups))
    monkeypatch.setenv("FILE_STORAGE_DIR", str(stored_files))
    get_settings.cache_clear()
    yield backups
    get_settings.cache_clear()


def _sets(backups: Path) -> list[str]:
    return sorted(p.name for p in backups.iterdir() if SET_NAME.match(p.name))


def _fail_pg_dump(monkeypatch) -> None:
    """Make the real pg_dump exit non-zero by giving it an option it does not know."""
    ops = _ops()
    real = ops.pg_dump_command

    def failing(*args, **kwargs):
        return [*real(*args, **kwargs), "--no-such-option-for-this-test"]

    monkeypatch.setattr(ops, "pg_dump_command", failing)


# 1 / AC1, AC5 ----------------------------------------------------------------------------------


def test_backup_writes_a_complete_set_matching_the_database_and_files(
    engine, committed, stored_files, cli_env, capsys
):
    from app.cli import main

    assert main(["backup"]) == 0
    out = capsys.readouterr()

    sets = _sets(cli_env)
    assert len(sets) == 1 and not list(cli_env.glob("*.partial"))
    folder = cli_env / sets[0]
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))

    assert manifest["format_version"] == 1
    assert manifest["database"] == TEST_URI.rsplit("/", 1)[-1]
    assert manifest["server_version"] and manifest["pg_dump_version"].startswith("pg_dump")
    created = datetime.fromisoformat(manifest["created_at"])
    assert created.utcoffset() == timedelta(0) and created.strftime("%Y%m%d-%H%M%S") == sets[0]
    with engine.connect() as conn:
        revision = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    assert manifest["alembic_revision"] == revision

    live = _live_counts(engine)
    assert manifest["tables"] == live
    assert live["organisation"] == 1 and live["app_user"] == 3  # the invented data is in the set

    dump = folder / "database.dump"
    assert dump.stat().st_size > 0 and manifest["dump_sha256"] == _sha256(dump)
    assert dump.read_bytes()[:5] == b"PGDMP"  # custom format

    expected = sorted(
        (p.relative_to(stored_files).as_posix(), p.stat().st_size, _sha256(p))
        for p in stored_files.rglob("*")
        if p.is_file()
    )
    assert len(expected) == 3
    assert sorted((e["path"], e["size"], e["sha256"]) for e in manifest["files"]) == expected
    for entry in manifest["files"]:
        copy = folder / "files" / entry["path"]
        assert copy.stat().st_size == entry["size"] and _sha256(copy) == entry["sha256"]

    # AC5: the output shows counts and checksums, never row contents.
    printed = out.out + out.err
    assert manifest["dump_sha256"] in printed
    for user in committed.users.values():
        assert user.username not in printed and user.full_name not in printed
        assert user.mobile not in printed and user.password_hash not in printed
    assert committed.organisation.name not in printed


# 2 / AC2 ---------------------------------------------------------------------------------------


def test_failing_pg_dump_leaves_only_a_partial_folder_and_exits_non_zero(
    committed, cli_env, monkeypatch, capsys
):
    from app.cli import main

    ops = _ops()
    ops.run_backup(now=T0)  # an older complete set that must survive
    # keep_sets = 1: had the failed run counted as a set, retention would remove the older one.
    monkeypatch.setitem(settings_stub.DEFAULTS, "backup.keep_sets", 1)
    _fail_pg_dump(monkeypatch)

    assert main(["backup"]) != 0
    assert _sets(cli_env) == [T0.strftime("%Y%m%d-%H%M%S")]
    partials = list(cli_env.glob("*.partial"))
    assert len(partials) == 1 and not (partials[0] / "manifest.json").exists()
    assert "failed" in capsys.readouterr().err.lower()


def test_failing_pg_dump_raises_from_the_backup_function(committed, cli_env, monkeypatch):
    ops = _ops()
    _fail_pg_dump(monkeypatch)
    with pytest.raises(ops.BackupError):
        ops.run_backup(now=T0)
    assert _sets(cli_env) == []


# 3 / AC3, AC4 ----------------------------------------------------------------------------------


def test_keep_sets_comes_from_the_settings_with_default_14():
    assert settings_stub.get_setting("backup.keep_sets") == 14


def test_fourth_backup_with_keep_three_removes_exactly_the_oldest_set(committed, cli_env, monkeypatch):
    ops = _ops()
    monkeypatch.setitem(settings_stub.DEFAULTS, "backup.keep_sets", 3)
    cli_env.mkdir(parents=True)
    unrelated = cli_env / "notes"
    unrelated.mkdir()
    fresh_partial = cli_env / (T0 + timedelta(hours=5)).strftime("%Y%m%d-%H%M%S.partial")
    fresh_partial.mkdir()
    stale_partial = cli_env / (T0 - timedelta(days=2)).strftime("%Y%m%d-%H%M%S.partial")
    stale_partial.mkdir()

    names = []
    for i in range(3):
        when = T0 + timedelta(hours=i)
        ops.run_backup(now=when)
        names.append(when.strftime("%Y%m%d-%H%M%S"))
    assert _sets(cli_env) == names

    fourth = T0 + timedelta(days=1, hours=3)
    result = ops.run_backup(now=fourth)
    names.append(fourth.strftime("%Y%m%d-%H%M%S"))

    assert _sets(cli_env) == names[1:]
    assert [p.name for p in result.removed_sets] == [names[0]]
    assert unrelated.exists() and fresh_partial.exists()
    assert not stale_partial.exists()  # a .partial older than one day is removed


def test_retention_never_removes_the_set_this_run_just_completed(committed, cli_env, monkeypatch):
    """If the clock moved backwards, the new set is named earlier than existing sets; it still stays."""
    ops = _ops()
    monkeypatch.setitem(settings_stub.DEFAULTS, "backup.keep_sets", 1)
    cli_env.mkdir(parents=True)
    for days in (1, 2):
        (cli_env / (T0 + timedelta(days=days)).strftime("%Y%m%d-%H%M%S")).mkdir()

    result = ops.run_backup(now=T0)

    assert result.path.name == T0.strftime("%Y%m%d-%H%M%S")
    assert (result.path / "manifest.json").is_file() and (result.path / "database.dump").is_file()
    assert result.path not in result.removed_sets
    assert _sets(cli_env) == [result.path.name]  # keep_sets still holds


# 8 / AC7 ---------------------------------------------------------------------------------------


def test_manifest_counts_describe_the_snapshot_not_writes_made_during_the_backup(
    engine, committed, cli_env, no_leftover_scratch
):
    ops = _ops()
    before = _live_counts(engine)
    with engine.connect() as conn:
        revision_before = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()

    def write_from_a_second_connection() -> None:
        with Session(bind=engine) as s:
            s.add(Organisation(code="BKW", name="Invented Writes During Backup"))
            s.delete(s.query(UserBranch).first())
            s.commit()

    result = ops.run_backup(now=T0, after_snapshot=write_from_a_second_connection)

    after = _live_counts(engine)
    assert after["organisation"] == before["organisation"] + 1
    assert after["user_branch"] == before["user_branch"] - 1
    assert result.manifest["tables"] == before
    assert result.manifest["alembic_revision"] == revision_before

    # AC7: the set restores to exactly what its manifest says, writes during the backup included.
    check = ops.run_restore_check(str(result.path))
    assert check.passed, check.problems
    assert not _database_exists(SCRATCH_DB) and not check.work_dir.exists()


# 9 / AC8 ---------------------------------------------------------------------------------------


def _backup_connections(engine) -> list[tuple[str, str]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT application_name, coalesce(state, '') FROM pg_stat_activity "
                "WHERE datname = current_database() AND pid <> pg_backend_pid() "
                "AND (application_name = :app OR state LIKE 'idle in transaction%')"
            ),
            {"app": _ops().APPLICATION_NAME},
        )
        return [(r[0], r[1]) for r in rows]


def test_no_backup_connection_is_left_open_after_a_failing_pg_dump(engine, committed, cli_env, monkeypatch):
    ops = _ops()
    seen_during: list[list[tuple[str, str]]] = []
    _fail_pg_dump(monkeypatch)

    with pytest.raises(ops.BackupError):
        ops.run_backup(now=T0, after_snapshot=lambda: seen_during.append(_backup_connections(engine)))

    # The snapshot transaction was really open while the backup ran ...
    assert (ops.APPLICATION_NAME, "idle in transaction") in seen_during[0]
    # ... and nothing of it is left afterwards (a closed backend can take a moment to leave the view).
    deadline = time.monotonic() + 5
    while _backup_connections(engine) and time.monotonic() < deadline:
        time.sleep(0.1)
    assert _backup_connections(engine) == []


# Restore and restore check (F-01-T09 part b) ---------------------------------------------------


def _admin_engine():
    return create_engine(_normalise(TEST_URI), poolclass=NullPool, isolation_level="AUTOCOMMIT")


def _uri_for(name: str, host: str | None = None) -> str:
    url = make_url(_normalise(TEST_URI)).set(database=name)
    if host is not None:
        url = url.set(host=host)
    return url.render_as_string(hide_password=False)


def _database_exists(name: str) -> bool:
    eng = _admin_engine()
    try:
        with eng.connect() as conn:
            found = conn.execute(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": name}).first()
            return found is not None
    finally:
        eng.dispose()


def _drop_database(name: str) -> None:
    # Only for databases these tests (or the code under test) created: names are fixed above.
    assert name.startswith(TEST_DB + "_")
    eng = _admin_engine()
    try:
        with eng.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    finally:
        eng.dispose()


def _relations(name: str) -> list[tuple[str, str]]:
    eng = create_engine(_uri_for(name), poolclass=NullPool)
    try:
        with eng.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT n.nspname, c.relname FROM pg_class c "
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname NOT IN ('pg_catalog', 'information_schema') "
                    "AND n.nspname NOT LIKE 'pg\\_%' ORDER BY 1, 2"
                )
            )
            return [(r[0], r[1]) for r in rows]
    finally:
        eng.dispose()


def _counts_in(name: str) -> dict[str, int]:
    eng = create_engine(_uri_for(name), poolclass=NullPool)
    try:
        return _live_counts(eng)
    finally:
        eng.dispose()


def _contents(uri: str) -> dict[str, str]:
    """A digest of every table's rows (compared, never printed), to prove values survive a restore."""
    eng = create_engine(_normalise(uri), poolclass=NullPool)
    try:
        with eng.connect() as conn:
            digests = {}
            for schema, table in _tables(conn):
                sql = (
                    f"SELECT md5(coalesce(string_agg(t::text, chr(10) ORDER BY t::text), '')) "  # noqa: S608
                    f'FROM "{schema}"."{table}" t'
                )
                digests[f"{schema}.{table}"] = conn.execute(text(sql)).scalar_one()
            return digests
    finally:
        eng.dispose()


def _tree(root: Path) -> list[tuple[str, bytes]]:
    return sorted((p.relative_to(root).as_posix(), p.read_bytes()) for p in root.rglob("*") if p.is_file())


@pytest.fixture
def target_databases():
    """Factory of empty databases on the test server; every one is dropped afterwards."""
    created: list[str] = []

    def make() -> str:
        name = f"{TEST_DB}_t4_{uuid.uuid4().hex[:8]}"
        eng = _admin_engine()
        try:
            with eng.connect() as conn:
                conn.execute(text(f'CREATE DATABASE "{name}" TEMPLATE template0'))
        finally:
            eng.dispose()
        created.append(name)
        return name

    yield make
    for name in created:
        _drop_database(name)
    assert not any(_database_exists(n) for n in created)


@pytest.fixture
def no_leftover_scratch():
    """restore-check's scratch database must not exist before the test or be left after it."""
    if _database_exists(SCRATCH_DB):
        pytest.fail(f"{SCRATCH_DB} exists before the test; not touching a database this run did not create")
    yield
    leaked = _database_exists(SCRATCH_DB)
    if leaked:
        _drop_database(SCRATCH_DB)  # created during this test, so ours to remove
    assert not leaked, f"{SCRATCH_DB} was left behind"


@pytest.fixture
def good_set(committed, cli_env) -> Path:
    return _ops().run_backup(now=T0).path


# Restore succeeds into an empty target ----------------------------------------------------------


def test_restore_into_an_empty_database_and_folder(good_set, target_databases, tmp_path, capsys):
    from app.cli import main

    target = target_databases()
    files_dir = tmp_path / "restored-files"
    manifest = json.loads((good_set / "manifest.json").read_text(encoding="utf-8"))

    code = main(["restore", str(good_set), "--database-uri", _uri_for(target), "--files-dir", str(files_dir)])
    out = capsys.readouterr()
    assert code == 0, out.err

    assert _counts_in(target) == manifest["tables"]
    assert _contents(_uri_for(target)) == _contents(TEST_URI)  # values too, not only counts
    assert _tree(files_dir) == _tree(good_set / "files")
    assert len(_tree(files_dir)) == len(manifest["files"]) == 3


def test_a_restore_that_fails_part_way_leaves_the_target_database_as_it_was(
    good_set, target_databases, tmp_path
):
    """The restore is one transaction: an error after tables and data exist rolls all of it back."""
    ops = _ops()
    target = target_databases()
    eng = create_engine(_uri_for(target), poolclass=NullPool)
    with eng.begin() as conn:  # an event trigger is not a relation, so the target still counts as empty
        conn.execute(
            text(
                "CREATE FUNCTION refuse_index() RETURNS event_trigger LANGUAGE plpgsql AS "
                "$$ BEGIN RAISE EXCEPTION 'invented failure part way'; END $$"
            )
        )
        conn.execute(
            text(
                "CREATE EVENT TRIGGER refuse_index ON ddl_command_end WHEN TAG IN ('CREATE INDEX') "
                "EXECUTE FUNCTION refuse_index()"
            )
        )
    eng.dispose()
    files_dir = tmp_path / "restored-files"

    with pytest.raises(ops.BackupError, match="psql"):
        ops.run_restore(good_set, _uri_for(target), files_dir)
    assert _relations(target) == []  # tables created before the failure were rolled back
    assert not files_dir.exists()  # files are copied only after the database restore succeeded


# 4 / AC1 ---------------------------------------------------------------------------------------


def test_restore_refuses_a_non_empty_target_database(good_set, target_databases, tmp_path, capsys):
    from app.cli import main

    target = target_databases()
    eng = create_engine(_uri_for(target), poolclass=NullPool)
    with eng.begin() as conn:  # one table in a schema other than public is enough to refuse
        conn.execute(text("CREATE SCHEMA other"))
        conn.execute(text("CREATE TABLE other.kept (id int)"))
        conn.execute(text("INSERT INTO other.kept VALUES (1)"))
    eng.dispose()
    files_dir = tmp_path / "restored-files"

    code = main(["restore", str(good_set), "--database-uri", _uri_for(target), "--files-dir", str(files_dir)])

    assert code != 0
    assert "not empty" in capsys.readouterr().err.lower()
    assert _relations(target) == [("other", "kept")]  # nothing restored
    assert _counts_in(target) == {"other.kept": 1}
    assert not files_dir.exists()  # nothing written


def test_restore_refuses_a_non_empty_target_folder(good_set, target_databases, tmp_path, capsys):
    from app.cli import main

    target = target_databases()
    files_dir = tmp_path / "restored-files"
    (files_dir / "sub").mkdir(parents=True)
    (files_dir / "sub" / "existing.txt").write_bytes(b"invented existing content")
    before = _tree(files_dir)

    code = main(["restore", str(good_set), "--database-uri", _uri_for(target), "--files-dir", str(files_dir)])

    assert code != 0
    assert "not empty" in capsys.readouterr().err.lower()
    assert _relations(target) == []  # the database was not written
    assert _tree(files_dir) == before


def test_restore_refuses_a_target_folder_that_is_a_file(good_set, target_databases, tmp_path):
    ops = _ops()
    target = target_databases()
    not_a_folder = tmp_path / "a-file"
    not_a_folder.write_bytes(b"x")
    with pytest.raises(ops.BackupError):
        ops.run_restore(good_set, _uri_for(target), not_a_folder)
    assert _relations(target) == [] and not_a_folder.read_bytes() == b"x"


def test_restore_refuses_the_configured_application_database(engine, good_set, tmp_path, capsys):
    from app.cli import main

    before = _live_counts(engine)
    files_dir = tmp_path / "restored-files"

    code = main(["restore", str(good_set), "--database-uri", TEST_URI, "--files-dir", str(files_dir)])

    assert code != 0
    assert "configured" in capsys.readouterr().err.lower()
    assert _live_counts(engine) == before
    assert not files_dir.exists()


@pytest.mark.parametrize(("configured_host", "target_host"), [("localhost", "127.0.0.1"), ("127.0.0.1", "")])
def test_restore_refuses_the_configured_database_under_another_address(
    good_set, target_databases, tmp_path, monkeypatch, configured_host, target_host
):
    """Even when the configured database is empty, another spelling of its address is refused."""
    ops = _ops()
    target = target_databases()
    monkeypatch.setenv("SQLALCHEMY_DATABASE_URI", _uri_for(target, host=configured_host))
    get_settings.cache_clear()
    files_dir = tmp_path / "restored-files"
    target_uri = _uri_for(target, host=target_host or None)
    if not target_host:
        url = make_url(target_uri)
        target_uri = url.set(host=None, port=url.port or 5432).render_as_string(hide_password=False)

    with pytest.raises(ops.BackupError, match="(?i)configured"):
        ops.run_restore(good_set, target_uri, files_dir)
    assert _relations(target) == [] and not files_dir.exists()


def test_restore_refuses_the_configured_database_by_server_identity(
    good_set, target_databases, tmp_path, monkeypatch
):
    """If the addresses look different (a host alias), the server-side identity still refuses."""
    ops = _ops()
    target = target_databases()
    monkeypatch.setenv("SQLALCHEMY_DATABASE_URI", _uri_for(target))
    get_settings.cache_clear()
    monkeypatch.setattr(ops, "same_address", lambda a, b: False)
    files_dir = tmp_path / "restored-files"

    with pytest.raises(ops.BackupError, match="(?i)configured"):
        ops.run_restore(good_set, _uri_for(target), files_dir)
    assert _relations(target) == [] and not files_dir.exists()


def test_restore_refuses_an_unknown_format_version(good_set, target_databases, tmp_path):
    ops = _ops()
    target = target_databases()
    manifest_path = good_set / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["format_version"] = 2
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    files_dir = tmp_path / "restored-files"

    with pytest.raises(ops.BackupError, match="format_version"):
        ops.run_restore(good_set, _uri_for(target), files_dir)
    assert _relations(target) == [] and not files_dir.exists()


# 5 / AC2 ---------------------------------------------------------------------------------------


def test_restore_refuses_a_set_whose_dump_checksum_differs(good_set, target_databases, tmp_path, capsys):
    from app.cli import main

    target = target_databases()
    with (good_set / "database.dump").open("ab") as fh:
        fh.write(b"\0")
    files_dir = tmp_path / "restored-files"

    code = main(["restore", str(good_set), "--database-uri", _uri_for(target), "--files-dir", str(files_dir)])

    assert code != 0
    assert "sha256" in capsys.readouterr().err.lower()
    assert _relations(target) == [] and not files_dir.exists()


# 6 / AC3 ---------------------------------------------------------------------------------------


def test_restore_check_on_a_good_set_passes_and_leaves_nothing_behind(
    good_set, cli_env, tmp_path, monkeypatch, capsys, no_leftover_scratch
):
    from app.cli import main

    work_root = tmp_path / "tmp"
    work_root.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(work_root))
    manifest = json.loads((good_set / "manifest.json").read_text(encoding="utf-8"))

    code = main(["restore-check"])  # no argument: the latest set
    out = capsys.readouterr()

    assert code == 0, out.out + out.err
    assert "pass" in out.out.lower()
    report = json.loads((good_set / "restore-check.json").read_text(encoding="utf-8"))
    assert report["result"] == "pass" and report["problems"] == []
    assert report["set"] == good_set.name
    assert report["tables"] == len(manifest["tables"]) and report["files"] == len(manifest["files"])
    assert report["rows"] == sum(manifest["tables"].values())
    assert not _database_exists(SCRATCH_DB)
    assert list(work_root.iterdir()) == []


def test_restore_check_picks_the_latest_set(committed, cli_env, no_leftover_scratch):
    ops = _ops()
    ops.run_backup(now=T0)
    latest = ops.run_backup(now=T0 + timedelta(hours=1)).path
    result = ops.run_restore_check()
    assert result.passed, result.problems
    assert result.report_path == latest / "restore-check.json"
    assert not (cli_env / T0.strftime("%Y%m%d-%H%M%S") / "restore-check.json").exists()


def test_restore_check_refuses_when_the_scratch_database_exists_and_keeps_it(
    good_set, cli_env, capsys, no_leftover_scratch
):
    from app.cli import main

    eng = _admin_engine()
    with eng.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{SCRATCH_DB}" TEMPLATE template0'))
    eng.dispose()
    try:
        code = main(["restore-check", str(good_set)])
        assert code != 0
        assert "exists" in capsys.readouterr().err.lower()
        assert _database_exists(SCRATCH_DB)  # not ours to drop
        assert not (good_set / "restore-check.json").exists()
    finally:
        _drop_database(SCRATCH_DB)


# 7 / AC4 ---------------------------------------------------------------------------------------


def test_restore_check_on_a_set_with_one_altered_file_fails_naming_it(
    good_set, cli_env, tmp_path, monkeypatch, capsys, no_leftover_scratch
):
    from app.cli import main

    work_root = tmp_path / "tmp"
    work_root.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(work_root))
    altered = good_set / "files" / "2" / "report.pdf"
    data = bytearray(altered.read_bytes())
    data[-1] ^= 0x01  # same size, different content
    altered.write_bytes(bytes(data))

    code = main(["restore-check", good_set.name])
    out = capsys.readouterr()

    assert code != 0
    assert "fail" in out.out.lower() and "2/report.pdf" in out.out
    report = json.loads((good_set / "restore-check.json").read_text(encoding="utf-8"))
    assert report["result"] == "fail"
    assert len(report["problems"]) == 1 and "2/report.pdf" in report["problems"][0]
    assert not _database_exists(SCRATCH_DB)
    assert list(work_root.iterdir()) == []


def test_restore_check_fails_when_a_table_count_differs_from_the_manifest(good_set, no_leftover_scratch):
    ops = _ops()
    manifest_path = good_set / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["tables"]["app_user"] += 1
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    result = ops.run_restore_check(str(good_set))

    assert not result.passed
    assert len(result.problems) == 1 and "app_user" in result.problems[0]
    assert not _database_exists(SCRATCH_DB) and not result.work_dir.exists()


def test_restore_check_fails_and_cleans_up_when_the_restore_fails(good_set, no_leftover_scratch):
    ops = _ops()
    with (good_set / "database.dump").open("ab") as fh:
        fh.write(b"\0")

    result = ops.run_restore_check(str(good_set))

    assert not result.passed and "sha256" in result.problems[0].lower()
    assert json.loads(result.report_path.read_text(encoding="utf-8"))["result"] == "fail"
    assert not _database_exists(SCRATCH_DB) and not result.work_dir.exists()


# Closing psql's input fails (psql stopped at an error with bytes still buffered) -----------------


def _fail_closing_psql_input(monkeypatch) -> None:
    """After the whole script is fed, closing psql's input raises as a broken pipe would."""
    ops = _ops()
    real = ops._feed_script

    def feed_then_break_close(source, sink, drop_transaction_timeout):
        real(source, sink, drop_transaction_timeout)

        def broken_close() -> None:
            del sink.close  # later closes (garbage collection) use the real method again
            raise BrokenPipeError(32, "Broken pipe")

        sink.close = broken_close

    monkeypatch.setattr(ops, "_feed_script", feed_then_break_close)


def test_restore_raises_backup_error_when_closing_psql_input_fails(
    good_set, target_databases, tmp_path, monkeypatch
):
    ops = _ops()
    target = target_databases()
    files_dir = tmp_path / "restored-files"
    _fail_closing_psql_input(monkeypatch)

    with pytest.raises(ops.BackupError, match="psql"):
        ops.run_restore(good_set, _uri_for(target), files_dir)
    assert _relations(target) == []  # psql was stopped before end of input: nothing committed
    assert not files_dir.exists()


def test_restore_check_reports_fail_when_closing_psql_input_fails(good_set, monkeypatch, no_leftover_scratch):
    ops = _ops()
    _fail_closing_psql_input(monkeypatch)

    result = ops.run_restore_check(str(good_set))

    assert not result.passed and "psql" in result.problems[0]
    report = json.loads((good_set / "restore-check.json").read_text(encoding="utf-8"))
    assert report["result"] == "fail" and report["problems"] == result.problems
    assert not _database_exists(SCRATCH_DB) and not result.work_dir.exists()
