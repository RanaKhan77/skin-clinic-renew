"""Command-line tools.

    python -m app.cli sync-permissions
    python -m app.cli bootstrap --org-code REN --org-name "..." --branch-code TVM --branch-name "..." \
        --username admin --full-name "..."          (password typed at a prompt, never an argument)
    python -m app.cli seed-synthetic --org-code DEMO   (development and test only; invented data)
    python -m app.cli backup                           (database and files into BACKUP_DIR; F-01-T09)
    python -m app.cli restore <set> --database-uri <uri> --files-dir <dir>   (into an empty target)
    python -m app.cli restore-check [<set>]            (latest set by default; scratch database)
    python -m app.cli migrate --kind trial|dry|final --organisation <code> --operator <username>
        [--source-label "<text>"] [--confirm-final]   (source from MIGRATION_SOURCE_ODBC; F-05)
    python -m app.cli mark-missed [--dry-run] [--now <ISO time>]   (every 15 minutes; F-08)
    python -m app.cli stock-snapshot [--date YYYY-MM-DD] [--dry-run]   (daily at 00:30; F-14)
"""

import argparse
import getpass
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.core.security import check_password_strength, hash_password
from app.models import registry  # noqa: F401
from app.modules.access.models import AppUser, UserBranch, UserRole
from app.modules.audit import service as _audit  # noqa: F401
from app.modules.org.models import Branch, Organisation
from app.modules.settings.service import get_setting


def _ask_password() -> str:
    min_len = int(get_setting("security.password_min_length"))
    while True:
        first = getpass.getpass("Password for the administrator: ")
        problem = check_password_strength(first, min_length=min_len)
        if problem:
            print(problem)
            continue
        if getpass.getpass("Type it again: ") != first:
            print("The two entries differ.")
            continue
        return first


def cmd_sync_permissions(_: argparse.Namespace) -> int:
    from app.modules.access.defaults import sync_permissions
    from app.modules.masters.system_values import ensure_system_values

    with get_sessionmaker()() as db:
        n = sync_permissions(db)
        for organisation_id in db.scalars(select(Organisation.id).order_by(Organisation.id)).all():
            ensure_system_values(db, organisation_id)
        db.commit()
    print(f"{n} permissions in the registry; seeded roles, new default grants and locked values added")
    return 0


def bootstrap(
    db: Session,
    *,
    org_code: str,
    org_name: str,
    branch_code: str,
    branch_name: str,
    username: str,
    full_name: str,
    password: str,
) -> AppUser:
    """Create an organisation with its first branch, the six seeded roles with their defaults
    (F-02-T03), the locked master values (F-04) and its first user, who holds the ``admin`` role.
    Does not commit."""
    from app.modules.access.defaults import seed_roles, sync_permissions
    from app.modules.masters.system_values import ensure_system_values

    sync_permissions(db)
    org = Organisation(code=org_code, name=org_name)
    db.add(org)
    db.flush()
    branch = Branch(organisation_id=org.id, code=branch_code, name=branch_name)
    db.add(branch)
    db.flush()
    admin_role = seed_roles(db, org.id)["admin"]
    ensure_system_values(db, org.id)
    user = AppUser(
        organisation_id=org.id,
        username=username,
        full_name=full_name,
        password_hash=hash_password(password),
        all_branches=True,
    )
    db.add(user)
    db.flush()
    db.add(UserRole(organisation_id=org.id, user_id=user.id, role_id=admin_role.id))
    db.add(UserBranch(organisation_id=org.id, user_id=user.id, branch_id=branch.id, is_default=True))
    db.flush()
    return user


def cmd_bootstrap(args: argparse.Namespace) -> int:
    with get_sessionmaker()() as db:
        if db.query(Organisation).filter_by(code=args.org_code).first():
            print(f"Organisation {args.org_code} already exists; nothing done.")
            return 1
        password = _ask_password()
        bootstrap(
            db,
            org_code=args.org_code,
            org_name=args.org_name,
            branch_code=args.branch_code,
            branch_name=args.branch_name,
            username=args.username,
            full_name=args.full_name,
            password=password,
        )
        db.commit()
    print(
        f"Created organisation {args.org_code}, branch {args.branch_code}, the six seeded roles and "
        f"administrator {args.username} (role admin)."
    )
    return 0


def cmd_seed_synthetic(args: argparse.Namespace) -> int:
    from app.devdata.synthetic import Synthetic

    if get_settings().ENVIRONMENT not in ("development", "test"):
        print("Refused: synthetic data is only for development and test databases.")
        return 2
    password = _ask_password()
    with get_sessionmaker()() as db:
        gen = Synthetic(db)
        world = gen.world(args.org_code, password=password, branch_count=args.branches)
        gen.masters(world)
        gen.pharmacy(world)
        gen.checklists(world)
        gen.patients(world)
        gen.appointments(world)
        gen.journeys(world)
        gen.assessments(world)
        gen.consultations(world, password=password)
        gen.followups(world)
        gen.billing(world)
        gen.notifications(world, world.users["admin"])
        db.commit()
        print("Users:", ", ".join(u.username for u in world.users.values()))
    return 0


def cmd_backup(_: argparse.Namespace) -> int:
    from app.ops.backup import BackupError, run_backup

    try:
        result = run_backup()
    except BackupError as exc:
        print(f"Backup failed: {exc}", file=sys.stderr)
        return 1
    m = result.manifest
    print(f"Backup set {result.path}")
    print(f"  database {m['database']} at revision {m['alembic_revision']}, dump sha256 {m['dump_sha256']}")
    print(f"  {len(m['tables'])} tables, {sum(m['tables'].values())} rows:")
    for table, count in m["tables"].items():
        print(f"    {table}: {count}")
    print(f"  {len(m['files'])} files, {sum(f['size'] for f in m['files'])} bytes")
    for removed in result.removed_sets:
        print(f"  removed older set {removed.name}")
    for removed in result.removed_partials:
        print(f"  removed unfinished {removed.name}")
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    from pathlib import Path

    from app.ops.backup import BackupError, resolve_set, run_restore

    try:
        set_path = resolve_set(args.set, Path(get_settings().BACKUP_DIR))
        result = run_restore(set_path, args.database_uri, Path(args.files_dir))
    except BackupError as exc:
        print(f"Restore failed: {exc}", file=sys.stderr)
        return 1
    m = result.manifest
    print(f"Restored set {result.set_path.name} (database {m['database']}, revision {m['alembic_revision']})")
    print(f"  {len(m['tables'])} tables, {sum(m['tables'].values())} rows; {len(m['files'])} files")
    print(f"  files into {result.files_dir}")
    print("  Run alembic upgrade head against it before use if the code is newer than the set.")
    return 0


def cmd_restore_check(args: argparse.Namespace) -> int:
    from app.ops.backup import BackupError, run_restore_check

    try:
        result = run_restore_check(args.set)
    except BackupError as exc:
        print(f"Restore check could not run: {exc}", file=sys.stderr)
        return 1
    r = result.report
    print(f"Restore check of set {r['set']}: {'PASS' if result.passed else 'FAIL'}")
    print(f"  {r['tables']} tables, {r['rows']} rows, {r['files']} files compared with the manifest")
    for problem in result.problems:
        print(f"  - {problem}")
    print(f"  report {result.report_path}")
    return 0 if result.passed else 1


def cmd_migrate(args: argparse.Namespace) -> int:
    import os

    from app.modules.migration.command import MISSING_SOURCE, run_command, source_from

    # Checked before the database is opened; the value itself is never printed or logged.
    if source_from(os.environ) is None:
        print(MISSING_SOURCE)
        return 2
    from app.modules.migration.source import OdbcReader

    with get_sessionmaker()() as db:
        code, lines = run_command(
            db,
            kind=args.kind,
            organisation_code=args.organisation,
            operator_username=args.operator,
            environ=os.environ,
            reader_factory=OdbcReader,
            confirm_final=args.confirm_final,
            source_label=args.source_label,
        )
    for line in lines:
        print(line)
    return code


def cmd_mark_missed(args: argparse.Namespace) -> int:
    """Store Scheduled appointments past their cut-off as Missed (F-08-T3). Prints counts only.
    Exit 0 when done or another run is in progress, 1 when an organisation failed, 2 for bad
    arguments."""
    from datetime import UTC, datetime

    from app.modules.appointments import missed

    now = None
    if args.now is not None:
        if get_settings().ENVIRONMENT not in ("development", "test"):
            print("Refused: --now is only for development and test databases.")
            return 2
        try:
            now = datetime.fromisoformat(args.now)
        except ValueError:
            print("--now must be an ISO date and time, for example 2026-12-18T10:30:00+05:30.")
            return 2
        if now.tzinfo is None:
            now = now.replace(tzinfo=UTC)
        now = now.astimezone(UTC)
    with get_sessionmaker()() as db:
        result = missed.run(db, now, dry_run=args.dry_run)
    if result.in_progress:
        print(missed.IN_PROGRESS)
        return 0
    label = " (dry run: nothing stored)" if result.dry_run else ""
    for one in result.organisations:
        state = f"failed ({one.failed})" if one.failed else f"checked {one.checked}, marked {one.marked}"
        print(f"Organisation {one.code}: {state}{label}")
    return 1 if result.failed else 0


def _plural(count: int, word: str, plural: str | None = None) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {plural or word + 's'}"


def cmd_stock_snapshot(args: argparse.Namespace) -> int:
    """Record the daily stock snapshot (F-14-T5): yesterday's closing stock per branch and batch, every
    missed day caught up, and the low-stock notice. Prints counts only. Exit 0 when done or another
    run is in progress, 1 when an organisation failed, 2 for bad arguments."""
    from datetime import date

    from app.modules.pharmacy import snapshot

    day = None
    if args.date is not None:
        try:
            day = date.fromisoformat(args.date)
        except ValueError:
            print("--date must be a past date, for example 2026-12-01.")
            return 2
    with get_sessionmaker()() as db:
        result = snapshot.run(db, day=day, dry_run=args.dry_run)
    if result.in_progress:
        print(snapshot.IN_PROGRESS)
        return 0
    label = " (dry run: nothing stored)" if result.dry_run else ""
    for one in result.organisations:
        if one.failed:
            state = f"failed ({one.failed})"
        else:
            not_ended = sum(1 for b in one.branches if b.not_ended)
            state = (
                f"{_plural(len(one.branches), 'branch', 'branches')}, {_plural(one.days, 'day')}, "
                f"{_plural(one.rows, 'row')}, {_plural(one.notified, 'low-stock notice')}"
            )
            if not_ended:
                state += f"; the day has not ended at {_plural(not_ended, 'branch', 'branches')}"
        print(f"Organisation {one.code}: {state}{label}")
    return 1 if result.failed else 0


def cmd_followups_overdue(args: argparse.Namespace) -> int:
    """Raise the daily overdue follow-up notice (F-16): one per branch with follow-ups that newly
    became overdue, to reception. Prints counts only. Exit 0 when done or another run is in progress,
    1 when an organisation failed, 2 for bad arguments."""
    from datetime import UTC, datetime

    from app.modules.followups import overdue

    now = None
    if args.now is not None:
        if get_settings().ENVIRONMENT not in ("development", "test"):
            print("Refused: --now is only for development and test databases.")
            return 2
        try:
            now = datetime.fromisoformat(args.now)
        except ValueError:
            print("--now must be an ISO date and time, for example 2026-12-18T07:00:00+05:30.")
            return 2
        if now.tzinfo is None:
            now = now.replace(tzinfo=UTC)
        now = now.astimezone(UTC)
    with get_sessionmaker()() as db:
        result = overdue.run(db, now, dry_run=args.dry_run)
    if result.in_progress:
        print(overdue.IN_PROGRESS)
        return 0
    label = " (dry run: nothing stored)" if result.dry_run else ""
    for one in result.organisations:
        if one.failed:
            state = f"failed ({one.failed})"
        else:
            state = (
                f"{_plural(len(one.branches), 'branch', 'branches')}, "
                f"{_plural(one.newly_overdue, 'follow-up')} newly overdue, {_plural(one.notified, 'notice')}"
            )
        print(f"Organisation {one.code}: {state}{label}")
    return 1 if result.failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("sync-permissions").set_defaults(func=cmd_sync_permissions)
    b = sub.add_parser("bootstrap")
    for name in ("org-code", "org-name", "branch-code", "branch-name", "username", "full-name"):
        b.add_argument(f"--{name}", required=True)
    b.set_defaults(func=cmd_bootstrap)
    s = sub.add_parser("seed-synthetic")
    s.add_argument("--org-code", default="DEMO")
    s.add_argument("--branches", type=int, default=2)
    s.set_defaults(func=cmd_seed_synthetic)
    sub.add_parser("backup").set_defaults(func=cmd_backup)
    r = sub.add_parser("restore")
    r.add_argument("set", help="set folder, or a set name in BACKUP_DIR")
    r.add_argument("--database-uri", required=True, help="an empty database; never the application's")
    r.add_argument("--files-dir", required=True, help="an empty or absent folder")
    r.set_defaults(func=cmd_restore)
    rc = sub.add_parser("restore-check")
    rc.add_argument("set", nargs="?", default=None, help="set folder or name; default the latest set")
    rc.set_defaults(func=cmd_restore_check)
    m = sub.add_parser("migrate", help="load the masters from a read-only copy of the current application")
    m.add_argument("--kind", required=True, choices=("trial", "dry", "final"))
    m.add_argument("--organisation", required=True, help="organisation code")
    m.add_argument("--operator", required=True, help="username holding migration.manage")
    m.add_argument("--source-label", default=None, help="a label for the source copy (never the connection)")
    m.add_argument("--confirm-final", action="store_true", help="required for --kind final")
    m.set_defaults(func=cmd_migrate)
    mm = sub.add_parser("mark-missed", help="store appointments past their cut-off as Missed")
    mm.add_argument("--dry-run", action="store_true", help="counts only; nothing is stored")
    mm.add_argument("--now", default=None, help="ISO time (development and test only)")
    mm.set_defaults(func=cmd_mark_missed)
    ss = sub.add_parser("stock-snapshot", help="record the daily closing stock of every batch")
    ss.add_argument("--date", default=None, help="record this one past day (YYYY-MM-DD)")
    ss.add_argument("--dry-run", action="store_true", help="counts only; nothing is stored")
    ss.set_defaults(func=cmd_stock_snapshot)
    fo = sub.add_parser("followups-overdue", help="raise the daily overdue follow-up notice per branch")
    fo.add_argument("--dry-run", action="store_true", help="counts only; nothing is stored")
    fo.add_argument("--now", default=None, help="ISO time (development and test only)")
    fo.set_defaults(func=cmd_followups_overdue)
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
