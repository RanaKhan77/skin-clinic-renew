"""Read the current application's database, read-only (F-05-T01; PRD #36 req. 1; REQ-MIG-101).

``SourceReader`` is the one way the migration reads a source. It offers only what a run needs:
the table list with row counts, a table's columns, a table's rows for named columns, and the
distinct values of one column (or of a few columns) with their counts, also limited to the rows of
given keys (``distinct_for_keys``, the keys sent as parameters). Every statement it sends
is a ``SELECT`` it built itself (``_BuiltSelect``); identifiers come from the source's own catalogue
and are bracket-quoted, and no value is ever placed in the SQL text. Anything else is refused
(``ReaderRefused``).

- ``OdbcReader``: Microsoft SQL Server through pyodbc, imported only inside it
  (``requirements-migration.txt``), so the API, CI and the tests never import it. The connection
  string comes from the ``migrate`` command (``MIGRATION_SOURCE_ODBC``); it is never logged,
  stored or echoed in an error. ``check_read_only`` accepts a READ_ONLY database, or a login whose
  every permission and role in the source database and at server scope is on a read-only
  allow-list (``write_refusal``); it fails closed. Grants in other databases of the instance and
  linked servers are outside the check and left to the operating instruction (README).
- ``SqliteReader``: a ``sqlite3`` file, for the invented source of the tests only.
"""

import re
from collections.abc import Callable, Iterator, Sequence
from typing import Any

SELECT_ONLY = "The source reader sends only SELECT statements it built itself."
KEYS_PER_READ = 500  # keys per statement of ``distinct_for_keys`` (SQL Server allows 2,100 parameters)


class ReaderRefused(Exception):
    """A statement, table or column the reader does not allow."""


class SourceUnavailable(Exception):
    """The source could not be opened; the message holds the driver's error class only."""


class _BuiltSelect:
    """A statement built by a reader; only its own reader runs it."""

    __slots__ = ("owner", "sql", "params")

    def __init__(self, owner: "SourceReader", sql: str, params: tuple[Any, ...] = ()) -> None:
        self.owner = owner
        self.sql = sql
        self.params = params


def quote(identifier: str) -> str:
    """Bracket-quote an identifier taken from the source's catalogue (SQL Server and SQLite)."""
    if not identifier or "]" in identifier or "\x00" in identifier:
        raise ReaderRefused("The source has a table or column name the reader cannot quote.")
    return f"[{identifier}]"


class SourceReader:
    """The interface every source reader offers. ``selects`` records each (table, columns) read."""

    def __init__(self) -> None:
        self.selects: list[tuple[str, tuple[str, ...]]] = []
        self._tables: dict[str, int] | None = None
        self._columns: dict[str, list[str]] = {}
        # Why ``check_read_only`` refused: scope and permission names only, never a securable.
        self.refusal: str | None = None

    # Catalogue statements, one per source kind.
    def _tables_sql(self) -> str:
        raise NotImplementedError

    def _columns_sql(self) -> str:
        raise NotImplementedError

    def _tables_params(self) -> tuple[Any, ...]:
        return ()

    def _columns_params(self, table: str) -> tuple[Any, ...]:
        return (table,)

    def _from(self, table: str) -> str:
        """The table as it is named after FROM: bracket-quoted (and schema-qualified by a reader
        that reads one schema)."""
        return quote(table)

    def _cursor_execute(self, sql: str, params: tuple[Any, ...]) -> list[tuple[Any, ...]]:
        raise NotImplementedError

    def _cursor_iter(self, sql: str, params: tuple[Any, ...]) -> Iterator[tuple[Any, ...]]:
        yield from self._cursor_execute(sql, params)

    def check_read_only(self) -> bool:
        """True when the source cannot be written through this connection."""
        raise NotImplementedError

    def close(self) -> None:
        raise NotImplementedError

    # The guard: only statements this reader built.
    def _build(self, sql: str, params: tuple[Any, ...] = ()) -> _BuiltSelect:
        return _BuiltSelect(self, sql, params)

    def _check(self, statement: object) -> _BuiltSelect:
        if (
            not isinstance(statement, _BuiltSelect)
            or statement.owner is not self
            or not statement.sql.lstrip().upper().startswith("SELECT ")
        ):
            raise ReaderRefused(SELECT_ONLY)
        return statement

    def _execute(self, statement: object) -> list[tuple[Any, ...]]:
        built = self._check(statement)
        return self._cursor_execute(built.sql, built.params)

    def _iterate(self, statement: object) -> Iterator[tuple[Any, ...]]:
        built = self._check(statement)
        yield from self._cursor_iter(built.sql, built.params)

    # What a run reads.
    def tables(self) -> dict[str, int]:
        """Every base table with its exact row count."""
        if self._tables is None:
            names = [r[0] for r in self._execute(self._build(self._tables_sql(), self._tables_params()))]
            self._tables = {
                name: int(self._execute(self._build(f"SELECT COUNT(*) FROM {self._from(name)}"))[0][0])  # noqa: S608
                for name in names
            }
        return dict(self._tables)

    def _table(self, table: str) -> str:
        names = {t.lower(): t for t in self.tables()}
        found = names.get(table.lower())
        if found is None:
            raise ReaderRefused("The source has no such table.")
        return found

    def columns(self, table: str) -> list[str]:
        name = self._table(table)
        if name not in self._columns:
            rows = self._execute(self._build(self._columns_sql(), self._columns_params(name)))
            self._columns[name] = [r[0] for r in rows]
        return list(self._columns[name])

    def _column_names(self, table: str, columns: Sequence[str]) -> list[str]:
        known = {c.lower(): c for c in self.columns(table)}
        found = []
        for column in columns:
            name = known.get(column.lower())
            if name is None:
                raise ReaderRefused("The source table has no such column.")
            found.append(name)
        if not found:
            raise ReaderRefused("A read names at least one column.")
        return found

    def rows(self, table: str, columns: Sequence[str]) -> Iterator[dict[str, Any]]:
        """The rows of ``table`` with only ``columns``, as dictionaries."""
        name = self._table(table)
        names = self._column_names(name, columns)
        self.selects.append((name, tuple(names)))
        # Identifiers from the source's catalogue, bracket-quoted; no value in the text.
        sql = f"SELECT {', '.join(quote(c) for c in names)} FROM {self._from(name)}"  # noqa: S608
        for row in self._iterate(self._build(sql)):
            yield dict(zip(names, row, strict=True))

    def distinct(self, table: str, column: str) -> list[tuple[Any, int]]:
        """The distinct values of one column with the number of rows carrying each."""
        name = self._table(table)
        (col,) = self._column_names(name, [column])
        self.selects.append((name, (f"DISTINCT {col}",)))
        sql = f"SELECT {quote(col)}, COUNT(*) FROM {self._from(name)} GROUP BY {quote(col)}"  # noqa: S608
        return [(r[0], int(r[1])) for r in self._execute(self._build(sql))]

    def distinct_rows(self, table: str, columns: Sequence[str]) -> list[tuple[dict[str, Any], int]]:
        """The distinct combinations of a few columns with the number of rows carrying each (the
        deleted treatments named on old procedure lines; never whole rows)."""
        name = self._table(table)
        names = self._column_names(name, columns)
        self.selects.append((name, tuple(f"DISTINCT {c}" for c in names)))
        listed = ", ".join(quote(c) for c in names)
        sql = f"SELECT {listed}, COUNT(*) FROM {self._from(name)} GROUP BY {listed}"  # noqa: S608
        return [(dict(zip(names, r[:-1], strict=True)), int(r[-1])) for r in self._execute(self._build(sql))]

    def distinct_for_keys(
        self, table: str, key_column: str, column: str, keys: Sequence[Any]
    ) -> list[tuple[Any, Any, int]]:
        """(key, value, rows) for the distinct values of ``column`` on the rows whose ``key_column`` is
        one of ``keys`` only, so the values of other keys are never read (F-07-T3: the answers of the
        choice questions, never a free-text answer). The keys travel as parameters, never in the
        text."""
        if not keys:
            return []
        name = self._table(table)
        key_col, col = self._column_names(name, [key_column, column])
        self.selects.append((name, (f"DISTINCT {key_col}", f"DISTINCT {col}")))
        found: list[tuple[Any, Any, int]] = []
        for start in range(0, len(keys), KEYS_PER_READ):
            chunk = tuple(keys[start : start + KEYS_PER_READ])
            marks = ", ".join("?" for _ in chunk)
            sql = (
                f"SELECT {quote(key_col)}, {quote(col)}, COUNT(*) FROM {self._from(name)} "  # noqa: S608
                f"WHERE {quote(key_col)} IN ({marks}) GROUP BY {quote(key_col)}, {quote(col)}"
            )
            found += [(r[0], r[1], int(r[2])) for r in self._execute(self._build(sql, chunk))]
        return found


# --- Is the source writable by this login? (PRD #36 req. 1; review F1; TL record O1) -------------
#
# "Writable" means any capability other than reading that the login holds in the source database
# (data, schema, permissions, principals) or at server scope, directly, through a role, by
# ownership, by implication or by an impersonation grant. One fixed statement collects the
# (scope, permission) pairs the login holds; Python compares them with an allow-list of read-only
# permissions and refuses anything else, including permissions a later SQL Server adds:
# - effective permissions (sys.fn_my_permissions, which already folds in role membership,
#   ownership, server-level implication and column grants) at SERVER and DATABASE level, on every
#   schema and on every user object of any type;
# - explicit GRANT / GRANT WITH GRANT on every other securable class (users, roles, logins, ...),
#   database-level through sys.user_token and server-level through sys.login_token; a grant WITH
#   GRANT OPTION is returned as "<permission> WITH GRANT OPTION", which the allow-list refuses
#   (review #38 F1 of 7805640143);
# - ownership of a database role or application role (an owner can add members);
# - role membership, of which only public, db_datareader and db_denydatawriter are allowed.
# The check fails closed: no visible DATABASE CONNECT row, a row without a name, or an error.
# Every text column takes the database's collation (COLLATE DATABASE_DEFAULT): the statement mixes
# server-collated catalogue columns with database-collated ones, and a restored copy whose
# collation differs from the instance's would otherwise fail the UNION (review #38 F2 of
# 7805640143).
#
# Boundary: grants the login holds in OTHER databases of the instance (master, msdb), linked
# servers, CLR and cross-database ownership chaining are outside this check; the operating
# instruction (a separate READ_ONLY copy read through a login with db_datareader only, README)
# covers them. A READ_ONLY database is accepted without this statement (tech spec #36, req. 1).
PERMISSIONS_SQL = (
    "SELECT 'SERVER' COLLATE DATABASE_DEFAULT AS scope,"
    " p.permission_name COLLATE DATABASE_DEFAULT AS permission_name"
    " FROM fn_my_permissions(NULL, 'SERVER') p"
    " UNION SELECT 'DATABASE' COLLATE DATABASE_DEFAULT, p.permission_name COLLATE DATABASE_DEFAULT"
    " FROM fn_my_permissions(NULL, 'DATABASE') p"
    " UNION SELECT 'SCHEMA' COLLATE DATABASE_DEFAULT, p.permission_name COLLATE DATABASE_DEFAULT"
    " FROM sys.schemas s CROSS APPLY fn_my_permissions(QUOTENAME(s.name), 'SCHEMA') p"
    " UNION SELECT 'OBJECT' COLLATE DATABASE_DEFAULT, p.permission_name COLLATE DATABASE_DEFAULT"
    " FROM sys.objects o"
    " CROSS APPLY fn_my_permissions(QUOTENAME(SCHEMA_NAME(o.schema_id)) + '.' + QUOTENAME(o.name),"
    " 'OBJECT') p WHERE o.is_ms_shipped = 0 AND o.parent_object_id = 0"
    " UNION SELECT ('GRANT ' + dp.class_desc) COLLATE DATABASE_DEFAULT,"
    " (CASE WHEN dp.state = 'W' THEN dp.permission_name + ' WITH GRANT OPTION' ELSE dp.permission_name END)"
    " COLLATE DATABASE_DEFAULT FROM sys.database_permissions dp"
    " JOIN sys.user_token ut ON ut.principal_id = dp.grantee_principal_id WHERE dp.state IN ('G', 'W')"
    " UNION SELECT ('GRANT ' + sp.class_desc) COLLATE DATABASE_DEFAULT,"
    " (CASE WHEN sp.state = 'W' THEN sp.permission_name + ' WITH GRANT OPTION' ELSE sp.permission_name END)"
    " COLLATE DATABASE_DEFAULT FROM sys.server_permissions sp"
    " JOIN sys.login_token lt ON lt.principal_id = sp.grantee_principal_id WHERE sp.state IN ('G', 'W')"
    " UNION SELECT 'OWNER' COLLATE DATABASE_DEFAULT, 'OWNERSHIP' COLLATE DATABASE_DEFAULT"
    " FROM sys.database_principals r WHERE r.type IN ('R', 'A')"
    " AND r.owning_principal_id IN (SELECT principal_id FROM sys.user_token)"
    " UNION SELECT 'ROLE' COLLATE DATABASE_DEFAULT, ut.name COLLATE DATABASE_DEFAULT"
    " FROM sys.user_token ut WHERE ut.type = 'ROLE'"
    " UNION SELECT 'SERVER ROLE' COLLATE DATABASE_DEFAULT, lt.name COLLATE DATABASE_DEFAULT"
    " FROM sys.login_token lt WHERE lt.type = 'SERVER ROLE'"
)

# Read-only permissions; a security boundary, so a constant and not a setting.
ALLOWED_PERMISSIONS = frozenset(
    {
        "CONNECT",
        "CONNECT SQL",
        "CONNECT ANY DATABASE",
        "SELECT",
        "SELECT ALL USER SECURABLES",
        "SHOWPLAN",
        "REFERENCES",
    }
)
ALLOWED_PERMISSION_PREFIX = "VIEW "
ALLOWED_ROLES = frozenset({"public", "db_datareader", "db_denydatawriter"})
ROLE_SCOPES = frozenset({"ROLE", "SERVER ROLE"})
# SQL Server's own fixed role names may be shown in a stop reason; a custom role name is not.
FIXED_ROLES = frozenset(
    {
        "db_owner",
        "db_datawriter",
        "db_ddladmin",
        "db_securityadmin",
        "db_accessadmin",
        "db_backupoperator",
        "sysadmin",
        "securityadmin",
        "serveradmin",
        "setupadmin",
        "processadmin",
        "diskadmin",
        "dbcreator",
        "bulkadmin",
    }
)
_WORD = re.compile(r"[A-Z][A-Z_ ]{0,59}")


def _shown(text: str) -> str:
    """A scope or permission name as SQL Server spells them; anything else is not echoed."""
    return text if _WORD.fullmatch(text) else "an unrecognised name"


def write_refusal(rows: Sequence[tuple[Any, ...]]) -> str | None:
    """Why the login is not read-only, from its (scope, permission) rows; None when it is."""
    held: set[tuple[str, str]] = set()
    for row in rows:
        scope, name = (row[0], row[1]) if len(row) >= 2 else (None, None)
        if scope is None or name is None:
            return "a permission row without a name (the login's permissions are not fully visible)"
        scope_text, name_text = str(scope).strip().upper(), str(name).strip()
        if scope_text in ROLE_SCOPES:
            if name_text.lower() not in ALLOWED_ROLES:
                role = name_text if name_text.lower() in FIXED_ROLES else "a role"
                return f"the login is a member of {role} at {scope_text} scope"
            continue
        permission = name_text.upper()
        if permission not in ALLOWED_PERMISSIONS and not permission.startswith(ALLOWED_PERMISSION_PREFIX):
            return f"the login holds {_shown(permission)} at {_shown(scope_text)} scope"
        held.add((scope_text, permission))
    if ("DATABASE", "CONNECT") not in held:
        return "the login's DATABASE CONNECT permission is not visible, so its permissions cannot be checked"
    return None


class OdbcReader(SourceReader):
    """SQL Server through ODBC, read-only (``ApplicationIntent=ReadOnly``; never commits).

    One schema is read: ``schema`` when given, else the login's default schema (``SCHEMA_NAME()``).
    The catalogue statements are limited to it and every table is named schema-qualified, so a
    table of another schema, or the same name in two schemas, is neither counted nor merged
    (review #38 F6)."""

    def __init__(
        self,
        connection_string: str,
        *,
        connect: Callable[..., Any] | None = None,
        schema: str | None = None,
    ) -> None:
        super().__init__()
        self._schema = schema
        if "applicationintent" not in connection_string.lower():
            connection_string = connection_string.rstrip(";") + ";ApplicationIntent=ReadOnly"
        if connect is None:
            import pyodbc

            connect = pyodbc.connect
        try:
            self._conn = connect(connection_string, autocommit=False, readonly=True)
        except Exception as exc:  # the driver's text can quote the connection string
            raise SourceUnavailable(f"Could not connect to the source ({type(exc).__name__}).") from None

    def schema(self) -> str:
        """The schema read; checked once to be quotable."""
        if self._schema is None:
            (name,) = self._execute(self._build("SELECT SCHEMA_NAME()"))[0]
            self._schema = str(name)
        quote(self._schema)
        return self._schema

    def _tables_sql(self) -> str:
        return (
            "SELECT TABLE_NAME FROM INFORMATION_SCHEMA.TABLES "
            "WHERE TABLE_SCHEMA = ? AND TABLE_TYPE = 'BASE TABLE' ORDER BY TABLE_NAME"
        )

    def _tables_params(self) -> tuple[Any, ...]:
        return (self.schema(),)

    def _columns_sql(self) -> str:
        return (
            "SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS "
            "WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ? ORDER BY ORDINAL_POSITION"
        )

    def _columns_params(self, table: str) -> tuple[Any, ...]:
        return (self.schema(), table)

    def _from(self, table: str) -> str:
        return f"{quote(self.schema())}.{quote(table)}"

    def _cursor_execute(self, sql: str, params: tuple[Any, ...]) -> list[tuple[Any, ...]]:
        cursor = self._conn.cursor()
        try:
            cursor.execute(sql, *params)
            return [tuple(r) for r in cursor.fetchall()]
        finally:
            cursor.close()

    def _cursor_iter(self, sql: str, params: tuple[Any, ...]) -> Iterator[tuple[Any, ...]]:
        cursor = self._conn.cursor()
        try:
            cursor.execute(sql, *params)
            while batch := cursor.fetchmany(500):
                for r in batch:
                    yield tuple(r)
        finally:
            cursor.close()

    def check_read_only(self) -> bool:
        """The database is READ_ONLY (accepted without a permission statement), or every permission
        and role the login holds is on the read-only allow-list (``write_refusal``). Fails closed:
        an error reading the permissions refuses, with the error's class only."""
        (updateability,) = self._execute(
            self._build("SELECT CAST(DATABASEPROPERTYEX(DB_NAME(), 'Updateability') AS nvarchar(20))")
        )[0]
        if str(updateability).upper() == "READ_ONLY":
            return True
        try:
            rows = self._execute(self._build(PERMISSIONS_SQL))
        except Exception as exc:  # the driver's text can quote names; only the class is kept
            self.refusal = f"the login's permissions could not be read ({type(exc).__name__})"
            return False
        self.refusal = write_refusal(rows)
        return self.refusal is None

    def close(self) -> None:
        try:
            self._conn.rollback()
        finally:
            self._conn.close()


class SqliteReader(SourceReader):
    """An invented source in a ``sqlite3`` file (tests only). Opened read-only unless
    ``read_only=False``, which a test uses to stand for a writable source."""

    def __init__(self, path: str, *, read_only: bool = True) -> None:
        import sqlite3

        super().__init__()
        self._read_only = read_only
        mode = "ro" if read_only else "rw"
        self._conn = sqlite3.connect(f"file:{path}?mode={mode}", uri=True)

    def _tables_sql(self) -> str:
        return "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"

    def _columns_sql(self) -> str:
        return "SELECT name FROM pragma_table_info(?) ORDER BY cid"

    def _cursor_execute(self, sql: str, params: tuple[Any, ...]) -> list[tuple[Any, ...]]:
        return [tuple(r) for r in self._conn.execute(sql, params).fetchall()]

    def check_read_only(self) -> bool:
        return self._read_only

    def close(self) -> None:
        self._conn.close()
