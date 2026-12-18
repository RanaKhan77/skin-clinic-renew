"""The ``migrate`` command (F-05-T01, T03; PRD #36 req. 1, 6, 11, 12).

    python -m app.cli migrate --kind trial|dry|final --organisation <code> --operator <username>
        [--source-label "<text>"] [--confirm-final]

The source is read only from the environment variable ``MIGRATION_SOURCE_ODBC`` (an ODBC connection
string to a restored, read-only copy). It is not an application setting, so the API never holds
it; it is never printed, logged or stored. The operator must be an active user of the organisation
holding ``migration.manage``. The output is the run's id, outcome and counts per table: no names,
phone numbers or clinical text (REQ-MIG-110).
"""

from collections.abc import Callable, Mapping, Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.access.models import AppUser
from app.modules.migration.engine import (
    RUN_PERMISSION,
    RunRefused,
    Section,
    operator_permissions,
    run_migration,
)
from app.modules.migration.models import RUN_KINDS, MigrationRun
from app.modules.migration.source import SourceReader
from app.modules.org.models import Organisation

ENV_VAR = "MIGRATION_SOURCE_ODBC"
LABEL_LEN = 150
MISSING_SOURCE = (
    f"Refused: set {ENV_VAR} in the environment to the ODBC connection string of the restored, "
    "read-only copy. It is read only from the environment and never stored or shown."
)


def source_from(environ: Mapping[str, str]) -> str | None:
    value = (environ.get(ENV_VAR) or "").strip()
    return value or None


def report(run: MigrationRun) -> list[str]:
    """The run as ids, outcomes and counts."""
    lines = [f"Migration run {run.id}: kind {run.kind}, status {run.status}"]
    if run.stop_reason:
        lines.append(f"  stopped: {run.stop_reason}")
    for group, title in (("tables", "table"), ("value_maps", "value map")):
        for name, counts in sorted((run.counts or {}).get(group, {}).items()):
            parts = ", ".join(f"{what} {n}" for what, n in sorted(counts.items()))
            lines.append(f"  {title} {name}: {parts}")
    lines.append(
        f"  issues: {len(run.issues or [])}; masters changed: {'yes' if run.masters_changed else 'no'}"
    )
    return lines


def run_command(
    db: Session,
    *,
    kind: str,
    organisation_code: str,
    operator_username: str,
    environ: Mapping[str, str],
    reader_factory: Callable[[str], SourceReader],
    confirm_final: bool = False,
    source_label: str | None = None,
    sections: Sequence[Section] | None = None,
) -> tuple[int, list[str]]:
    """Check the command's inputs and run. Returns the exit code and the lines to print."""
    connection = source_from(environ)
    if connection is None:
        return 2, [MISSING_SOURCE]
    if kind not in RUN_KINDS:
        return 2, [f"Refused: --kind is one of {', '.join(RUN_KINDS)}."]
    if kind == "final" and not confirm_final:
        return 2, ["Refused: a final run needs --confirm-final."]
    if source_label is not None and len(source_label) > LABEL_LEN:
        return 2, [f"Refused: --source-label is at most {LABEL_LEN} characters."]
    organisation = db.scalar(select(Organisation).where(Organisation.code == organisation_code))
    if organisation is None:
        return 2, ["Refused: no organisation has that code."]
    operator = db.scalar(
        select(AppUser).where(
            AppUser.organisation_id == organisation.id,
            func.lower(AppUser.username) == operator_username.lower(),
        )
    )
    if operator is None or RUN_PERMISSION not in operator_permissions(db, organisation.id, operator.id):
        return 2, [
            f"Refused: the operator must be an active user of the organisation holding {RUN_PERMISSION}."
        ]
    try:
        run = run_migration(
            db,
            organisation_id=organisation.id,
            operator_id=operator.id,
            kind=kind,
            reader_factory=lambda: reader_factory(connection),
            source_label=source_label,
            sections=sections,
        )
    except RunRefused as exc:
        return 3, [f"Refused: {exc}"]
    return (0 if run.status in ("succeeded", "rolled_back") else 1), report(run)
