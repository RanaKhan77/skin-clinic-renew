"""The master review (F-05-T4 / Master PRD F-05-T07; PRD #36 req. 10, 11, 12; REQ-MD-004, DM-Q-04;
tech spec #36 §Contracts, Open architecture decisions 4 and 5).

One screen lists every loaded master with its counts, the values loaded inactive and why, the
added fields the clinic must fill, the value maps and the seeded lists, and records the clinic's
sign-off. Everything is limited to the actor's organisation (inv#2).

What is shown (REQ-MIG-110): run and issue data are table names, legacy keys, record ids, rule
codes and counts only. The master values themselves (names of treatments, brands, payment modes)
and the old free-text values of the value maps are shown because reviewing them is the purpose of
the screen; a patient's name, phone number or clinical text is never read by a run and never
returned here.

The reception intake checklist (F-07-T3) is an entry too: its required added field lists the active
choice questions of the current version without an option, so the sign-off waits for them.

A run that inserts or updates a master clears the sign-off (``engine.run_migration``); a value-map
change made here clears it too (``clear_for_user``). A dry run and a run that changes nothing keep
it.
"""

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Select, case, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, NotFound
from app.core.request_context import Actor
from app.core.scoping import ensure_visible, scoped
from app.core.versioning import check_version
from app.modules.access.models import AppUser, Role
from app.modules.checklists import rules as checklist_rules
from app.modules.checklists.models import ChecklistOption, ChecklistQuestion
from app.modules.checklists.service import current_version
from app.modules.masters.catalogue import MASTERS
from app.modules.masters.models.treatments import ProcedureMaster, TreatmentCategory
from app.modules.migration.engine import LOCK_NAMESPACE
from app.modules.migration.models import (
    MUST_MAP_KINDS,
    VALUE_MAP_KINDS,
    MasterReviewSignoff,
    MigrationMap,
    MigrationRun,
    MigrationValueMap,
)
from app.modules.migration.starting_values import NOT_A_TREATMENT, STARTING_VALUES
from app.modules.migration.value_maps import normalise
from app.modules.org.models import Department

REVIEWED_KINDS = ("trial", "final")
CHECKLIST = "reception-intake-checklist"
MAX_LISTED = 500  # a technical limit on the lists of one response, not a business value
INACTIVE_IN_SOURCE = "inactive_in_source"
KIND_TITLES = {
    "payment_mode": "Payment modes",
    "gender": "Genders",
    "bill_category": "Bill types",
    "appointment_type": "Appointment types",
    "purchase_type": "Purchase types",
    "referral_source": "Referral sources",
    "bill_series": "Bill number series",
    "role_template": "Role templates",
    "treatment_category": "Treatment categories",
}


@dataclass(frozen=True)
class Entry:
    """A loaded master shown on the review: a catalogue master or an organisation list."""

    key: str
    title: str
    model: Any
    admin_key: str | None  # the Admin › Masters key where its values are changed, if it has one


def _entries() -> list[Entry]:
    found = [Entry(m.key, m.title, m.model, m.key) for m in MASTERS.values()]
    found += [
        Entry("departments", "Departments", Department, None),
        Entry("roles", "Roles", Role, None),
        Entry("users", "Users", AppUser, None),
        # F-07-T3: version 1 of the reception intake checklist, from Tbl_Questionnaire; its kinds and
        # options are reviewed and completed on Settings › Checklists (decision 5).
        Entry(CHECKLIST, "Reception intake checklist", ChecklistQuestion, None),
    ]
    return [e for e in found if hasattr(e.model, "legacy_id")]


ENTRIES = _entries()
BY_KEY = {e.key: e for e in ENTRIES}
BY_TABLE = {e.model.__tablename__: e for e in ENTRIES}


def _display(record: Any) -> str:
    for name in ("name", "full_name", "code", "username", "text"):
        value = getattr(record, name, None)
        if value:
            return str(value)
    return f"#{record.id}"


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _name_of(db: Session, user_id: int | None) -> str | None:
    user = db.get(AppUser, user_id) if user_id is not None else None
    return user.full_name if user is not None else None


# --- Runs ------------------------------------------------------------------------------------------


def _runs(actor: Actor) -> Select[Any]:
    return scoped(select(MigrationRun), MigrationRun, actor)


def run_summary(db: Session, run: MigrationRun) -> dict[str, Any]:
    return {
        "id": run.id,
        "kind": run.kind,
        "status": run.status,
        "operator": _name_of(db, run.operator_id),
        "started_at": _iso(run.started_at),
        "finished_at": _iso(run.finished_at),
        "masters_changed": run.masters_changed,
        "issues": len(run.issues or []),
        "stop_reason": run.stop_reason,
    }


def list_runs(db: Session, actor: Actor) -> list[dict[str, Any]]:
    runs = db.scalars(_runs(actor).order_by(MigrationRun.id.desc()).limit(MAX_LISTED))
    return [run_summary(db, run) for run in runs]


def get_run(db: Session, actor: Actor, run_id: int) -> dict[str, Any]:
    run = ensure_visible(db.get(MigrationRun, run_id), actor)
    return {
        **run_summary(db, run),
        "counts": run.counts or {"tables": {}, "value_maps": {}},
        "issues": run.issues or [],
        "inventory": run.inventory,
    }


def _tables(run: MigrationRun) -> list[dict[str, Any]]:
    found = []
    for table, counts in sorted(((run.counts or {}).get("tables") or {}).items()):
        found.append(
            {
                "table": table,
                "read": counts.get("read", 0),
                "added": counts.get("added", 0),
                "updated": counts.get("updated", 0),
                "unchanged": counts.get("unchanged", 0),
                "archived": counts.get("archived", 0) + counts.get("archived_updated", 0),
                "issues": counts.get("issues", 0),
            }
        )
    return found


def last_run(db: Session, actor: Actor) -> MigrationRun | None:
    query = _runs(actor).where(MigrationRun.status != "running").order_by(MigrationRun.id.desc()).limit(1)
    found: MigrationRun | None = db.scalar(query)
    return found


def review_run(db: Session, actor: Actor) -> MigrationRun | None:
    """The run the review covers: the latest completed trial or final run."""
    query = (
        _runs(actor)
        .where(MigrationRun.kind.in_(REVIEWED_KINDS), MigrationRun.status == "succeeded")
        .order_by(MigrationRun.id.desc())
        .limit(1)
    )
    found: MigrationRun | None = db.scalar(query)
    return found


# --- Masters, inactive values and added fields --------------------------------------------------------


def _loaded(model: Any, actor: Actor) -> Select[Any]:
    return scoped(select(model).where(model.legacy_id.is_not(None)), model, actor)


def _issue_index(run: MigrationRun | None) -> dict[str, list[dict[str, Any]]]:
    found: dict[str, list[dict[str, Any]]] = {}
    for issue in (run.issues if run is not None else None) or []:
        if issue.get("legacy_id") is not None:
            found.setdefault(str(issue["legacy_id"]), []).append(issue)
    return found


def _reasons(record: Any, table: str, issues: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """The rule codes (and fields) the run listed for this record; a record the source itself had
    inactive has none."""
    reasons: list[dict[str, Any]] = []
    for issue in issues.get(str(record.legacy_id), []):
        if issue["table"] != record.legacy_table and issue.get("target_table") != table:
            continue
        reason = {"rule": issue["rule"], "field": issue.get("field")}
        if reason not in reasons:
            reasons.append(reason)
    return reasons or [{"rule": INACTIVE_IN_SOURCE, "field": None}]


@dataclass(frozen=True)
class AddedField:
    """A field the current application does not have, which the clinic fills (REQ-MD-004)."""

    field: str
    label: str
    required: bool  # a required field left empty keeps the review from being signed off
    missing: Callable[[Session, Actor], list[Any]]  # the active loaded records that need it
    proposal: Callable[[Session, Actor, Any], str | None] | None = None


def _active_procedures(db: Session, actor: Actor) -> Select[Any]:
    return _loaded(ProcedureMaster, actor).where(ProcedureMaster.is_active.is_(True))


def _category_missing(db: Session, actor: Actor) -> list[Any]:
    """Treatments with no category of their own and none from a reviewed ``treatment_category``
    map: a category the clinic chose on the map fills the field (Product Owner decision at F-05
    Verify), and the next run sets it on the treatment."""
    mapped = set(
        db.scalars(
            scoped(select(MigrationValueMap.old_value_key), MigrationValueMap, actor).where(
                MigrationValueMap.kind == "treatment_category",
                MigrationValueMap.target_id.is_not(None),
                MigrationValueMap.reviewed_at.is_not(None),
            )
        )
    )
    return [
        record
        for record in db.scalars(
            _active_procedures(db, actor).where(ProcedureMaster.treatment_category_id.is_(None))
        )
        if normalise(record.name) not in mapped
    ]


def _category_proposal(db: Session, actor: Actor, record: ProcedureMaster) -> str | None:
    """What the ``treatment_category`` value map proposes for the treatment, if anything."""
    found = db.scalar(
        scoped(select(MigrationValueMap), MigrationValueMap, actor).where(
            MigrationValueMap.kind == "treatment_category",
            MigrationValueMap.old_value_key == normalise(record.name),
        )
    )
    if found is None or found.target_id is None:
        return None
    category = db.get(TreatmentCategory, found.target_id)
    return category.name if category is not None else None


def _money_entries(db: Session, actor: Actor) -> list[Any]:
    """Treatments in the money-entry category that still count as treatments."""
    return list(
        db.scalars(
            _active_procedures(db, actor)
            .join(TreatmentCategory, TreatmentCategory.id == ProcedureMaster.treatment_category_id)
            .where(TreatmentCategory.name == NOT_A_TREATMENT, ProcedureMaster.is_clinical.is_(True))
        )
    )


def _consent_to_confirm(db: Session, actor: Actor) -> list[Any]:
    """Treatments whose category asks for consent while the treatment does not."""
    return list(
        db.scalars(
            _active_procedures(db, actor)
            .join(TreatmentCategory, TreatmentCategory.id == ProcedureMaster.treatment_category_id)
            .where(TreatmentCategory.consent_required.is_(True), ProcedureMaster.consent_required.is_(False))
        )
    )


def _questions_without_options(db: Session, actor: Actor) -> list[Any]:
    """The active choice questions of the current reception-intake version without an active option
    (a migrated question with no recorded answers): ``checklists.rules.not_ready``, the one readiness
    rule. The clinic enters their options on Settings › Checklists (tech spec #70 decision 5)."""
    version = current_version(db, actor.organisation_id, checklist_rules.RECEPTION_INTAKE)
    if version is None:
        return []
    questions = list(
        db.scalars(
            scoped(select(ChecklistQuestion), ChecklistQuestion, actor)
            .where(ChecklistQuestion.template_version_id == version.id)
            .order_by(ChecklistQuestion.sort_order, ChecklistQuestion.id)
        )
    )
    active_options: dict[int, list[int]] = {}
    if questions:
        for question_id, option_key in db.execute(
            select(ChecklistOption.question_id, ChecklistOption.option_key).where(
                ChecklistOption.question_id.in_([q.id for q in questions]),
                ChecklistOption.is_active.is_(True),
            )
        ):
            active_options.setdefault(question_id, []).append(option_key)
    state = [
        checklist_rules.Question(
            key=q.question_key,
            text=q.text,
            kind=q.kind,
            is_active=q.is_active,
            sort_order=q.sort_order,
            options=tuple(checklist_rules.Option(k, "") for k in active_options.get(q.id, [])),
        )
        for q in questions
    ]
    waiting = set(checklist_rules.not_ready(state))
    return [q for q in questions if q.question_key in waiting]


ADDED_FIELDS: dict[str, tuple[AddedField, ...]] = {
    CHECKLIST: (AddedField("options", "Kind and options", True, _questions_without_options),),
    "treatments": (
        AddedField("treatment_category_id", "Category", True, _category_missing, _category_proposal),
        AddedField(
            "is_clinical",
            "Clinical (off for money entries)",
            True,
            _money_entries,
            lambda db, actor, record: "Off",
        ),
        AddedField("consent_required", "Consent required", False, _consent_to_confirm, lambda *_: "Yes"),
    ),
}


def _master_rows(db: Session, actor: Actor, run: MigrationRun | None) -> dict[str, Any]:
    masters: list[dict[str, Any]] = []
    inactive: list[dict[str, Any]] = []
    to_fill: list[dict[str, Any]] = []
    issues = _issue_index(run)
    open_fields = inactive_total = to_fill_total = 0
    for entry in ENTRIES:
        model = entry.model
        counts = db.execute(
            scoped(
                select(
                    func.count(), func.coalesce(func.sum(case((model.is_active.is_(True), 1), else_=0)), 0)
                ),
                model,
                actor,
            ).where(model.legacy_id.is_not(None))
        ).one()
        loaded, active = int(counts[0]), int(counts[1])
        if loaded == 0:
            continue
        fields = []
        required_missing = 0
        for added in ADDED_FIELDS.get(entry.key, ()):
            records = added.missing(db, actor)
            fields.append(
                {
                    "field": added.field,
                    "label": added.label,
                    "required": added.required,
                    "missing": len(records),
                }
            )
            if added.required:
                required_missing += len(records)
                to_fill_total += len(records)
                for record in records[:MAX_LISTED]:
                    to_fill.append(
                        {
                            "master": entry.key,
                            "field": added.field,
                            "label": added.label,
                            "record_id": record.id,
                            "name": _display(record),
                            "proposed": added.proposal(db, actor, record) if added.proposal else None,
                        }
                    )
        open_fields += required_missing
        table = model.__tablename__
        inactive_total += loaded - active
        for record in db.scalars(
            _loaded(model, actor)
            .where(model.is_active.is_(False))
            .order_by(model.id)
            .limit(max(MAX_LISTED - len(inactive), 0))
        ):
            if len(inactive) < MAX_LISTED:
                inactive.append(
                    {
                        "master": entry.key,
                        "master_title": entry.title,
                        "record_id": record.id,
                        "name": _display(record),
                        "legacy_table": record.legacy_table,
                        "legacy_key": record.legacy_id,
                        "reasons": _reasons(record, table, issues),
                    }
                )
        masters.append(
            {
                "key": entry.key,
                "title": entry.title,
                "admin_key": entry.admin_key,
                "loaded": loaded,
                "active": active,
                "inactive": loaded - active,
                "needs_attention": (loaded - active) + required_missing,
                "added_fields": fields,
            }
        )
    return {
        "masters": masters,
        "inactive": inactive,
        "to_fill": to_fill,
        "open_fields": open_fields,
        "inactive_total": inactive_total,
        "to_fill_total": to_fill_total,
    }


# --- Value maps and seeded lists --------------------------------------------------------------------


def _value_maps(actor: Actor) -> Select[Any]:
    return scoped(select(MigrationValueMap), MigrationValueMap, actor)


def _without_target() -> Any:
    """An entry that still needs a value: no target, and not "not a value" unless its kind must be
    mapped (``MUST_MAP_KINDS``)."""
    return MigrationValueMap.target_id.is_(None) & (
        MigrationValueMap.not_a_value.is_(False) | MigrationValueMap.kind.in_(MUST_MAP_KINDS)
    )


def _open_value_maps(db: Session, actor: Actor) -> int:
    return int(
        db.scalar(
            scoped(select(func.count()).select_from(MigrationValueMap), MigrationValueMap, actor).where(
                _without_target()
            )
        )
        or 0
    )


def _value_map_summary(db: Session, actor: Actor) -> list[dict[str, Any]]:
    rows = db.execute(
        scoped(
            select(
                MigrationValueMap.kind,
                func.count(),
                func.coalesce(func.sum(case((_without_target(), 1), else_=0)), 0),
                func.coalesce(func.sum(case((MigrationValueMap.reviewed_at.is_not(None), 1), else_=0)), 0),
            ).group_by(MigrationValueMap.kind),
            MigrationValueMap,
            actor,
        )
    ).all()
    found = {kind: (int(total), int(open_), int(reviewed)) for kind, total, open_, reviewed in rows}
    return [
        {
            "kind": kind,
            "title": KIND_TITLES[kind],
            "total": found[kind][0],
            "without_target": found[kind][1],
            "reviewed": found[kind][2],
        }
        for kind in VALUE_MAP_KINDS
        if kind in found
    ]


def _seeded(db: Session, actor: Actor) -> list[dict[str, Any]]:
    found: dict[str, list[int]] = {}
    for row in db.scalars(
        scoped(select(MigrationMap), MigrationMap, actor)
        .where(MigrationMap.legacy_table == STARTING_VALUES)
        .order_by(MigrationMap.id)
    ):
        found.setdefault(row.target_table, []).append(row.target_id)
    lists = []
    for table, ids in found.items():
        entry = BY_TABLE.get(table)
        if entry is None:
            continue
        records = db.scalars(
            scoped(select(entry.model).where(entry.model.id.in_(ids)), entry.model, actor).order_by(
                entry.model.id
            )
        )
        values = [{"id": r.id, "name": _display(r), "is_active": r.is_active} for r in records]
        lists.append({"master": entry.key, "title": entry.title, "values": values})
    return sorted(lists, key=lambda item: item["title"])


def list_value_maps(db: Session, actor: Actor, kind: str) -> dict[str, Any]:
    if kind not in VALUE_MAP_KINDS:
        raise AppError("Unknown value-map kind.", code="unknown_kind", field="kind", status_code=422)
    rows = list(
        db.scalars(
            _value_maps(actor).where(MigrationValueMap.kind == kind).order_by(MigrationValueMap.old_value_key)
        )
    )
    entry = BY_TABLE.get(rows[0].target_table) if rows else None
    targets: list[dict[str, Any]] = []
    names: dict[int, str] = {}
    if entry is not None:
        model = entry.model
        for record in db.scalars(
            scoped(select(model).where(model.is_active.is_(True)), model, actor).order_by(model.id)
        ):
            targets.append({"id": record.id, "name": _display(record)})
        for record in db.scalars(
            scoped(
                select(model).where(model.id.in_([r.target_id for r in rows if r.target_id])), model, actor
            )
        ):
            names[record.id] = _display(record)
    return {
        "kind": kind,
        "title": KIND_TITLES[kind],
        "items": [_item(row, names.get(row.target_id) if row.target_id else None) for row in rows],
        "targets": targets,
        "not_a_value_allowed": kind not in MUST_MAP_KINDS,
    }


def _item(row: MigrationValueMap, target_name: str | None) -> dict[str, Any]:
    return {
        "id": row.id,
        "kind": row.kind,
        "old_value": row.old_value,
        "source": row.source,
        "row_count": row.row_count,
        "target_id": row.target_id,
        "target_name": target_name,
        "not_a_value": row.not_a_value,
        "proposed_by": row.proposed_by,
        "reviewed": row.reviewed_at is not None,
        "version": row.version,
    }


def take_review_lock(db: Session, actor: Actor) -> None:
    """The organisation's run lock (``engine.LOCK_NAMESPACE``) for this transaction, or 409
    ``migration_running``. Taken by every write that changes the sign-off or what it covers (the
    sign-off and a value-map change); a run holds it for its whole length. Transaction-level, so
    PostgreSQL releases it at the request's commit or rollback (Verify D1). It is tried, not waited
    for: a run can take minutes, and a user's edit should not hang behind it."""
    params = {"ns": LOCK_NAMESPACE, "org": actor.organisation_id}
    if not db.execute(text("SELECT pg_try_advisory_xact_lock(:ns, :org)"), params).scalar():
        raise Conflict(
            "A migration run, a sign-off or a value-map change is in progress. Try again in a moment.",
            code="migration_running",
        )


def change_value_map(
    db: Session,
    actor: Actor,
    entry_id: int,
    *,
    target_id: int | None,
    not_a_value: bool | None,
    version: int | None,
) -> dict[str, Any]:
    """Map an old value to a value of the kind's master (active, of this organisation) or mark it as
    not a value; the version loaded must be current. Clears the sign-off.

    It takes the organisation's run lock for its transaction first, as ``sign_off`` does, so a
    value-map change and a sign-off are taken one at a time: a sign-off can never be recorded over
    a review a concurrent change has already altered (final acceptance S1)."""
    take_review_lock(db, actor)
    row = ensure_visible(db.get(MigrationValueMap, entry_id), actor)
    if (target_id is None) == (not_a_value is not True):
        raise AppError(
            "Choose one value, or mark the old value as not a value.", code="invalid_change", status_code=422
        )
    if not_a_value is True and row.kind in MUST_MAP_KINDS:
        raise AppError(
            "Every old value of this list must be mapped to a value.",
            code="value_required",
            field="not_a_value",
            status_code=422,
        )
    check_version(row, version)
    target_name = None
    if target_id is not None:
        entry = BY_TABLE.get(row.target_table)
        if entry is None:
            raise NotFound("Record not found.")
        target = ensure_visible(db.get(entry.model, target_id), actor)
        if not target.is_active:
            raise AppError(
                "Choose an active value.", code="inactive_target", field="target_id", status_code=422
            )
        target_name = _display(target)
    row.target_id, row.not_a_value = target_id, not_a_value is True
    row.reviewed_by, row.reviewed_at = actor.user_id, datetime.now(UTC)
    clear_for_user(db, actor)
    db.flush()
    return _item(row, target_name)


# --- Sign-off ---------------------------------------------------------------------------------------


def clear_for_user(db: Session, actor: Actor) -> None:
    now = datetime.now(UTC)
    for signoff in db.scalars(
        scoped(select(MasterReviewSignoff), MasterReviewSignoff, actor).where(
            MasterReviewSignoff.is_active.is_(True)
        )
    ):
        signoff.is_active = False
        signoff.cleared_at = now
        signoff.cleared_by_user_id = actor.user_id


def _signoff_state(
    db: Session, actor: Actor, open_counts: dict[str, int], run: MigrationRun | None
) -> dict[str, Any]:
    active = db.scalar(
        scoped(select(MasterReviewSignoff), MasterReviewSignoff, actor)
        .where(MasterReviewSignoff.is_active.is_(True))
        .order_by(MasterReviewSignoff.id.desc())
        .limit(1)
    )
    cleared = None
    if active is None:
        cleared = db.scalar(
            scoped(select(MasterReviewSignoff), MasterReviewSignoff, actor)
            .where(MasterReviewSignoff.cleared_at.is_not(None))
            .order_by(MasterReviewSignoff.id.desc())
            .limit(1)
        )
    shown = active or cleared
    complete = run is not None and not any(open_counts.values())
    state: dict[str, Any] = {
        "state": "signed" if active else ("cleared" if cleared else "none"),
        "complete": complete,
        "open": open_counts,
        "run_id": shown.run_id if shown else None,
        "signed_by": _name_of(db, shown.signed_by) if shown else None,
        "signed_at": _iso(shown.signed_at) if shown else None,
        "cleared_at": _iso(cleared.cleared_at) if cleared else None,
        "cleared_by": None,
    }
    if cleared is not None:
        state["cleared_by"] = "run" if cleared.cleared_by_run_id is not None else "user"
    return state


def _payload(db: Session, actor: Actor) -> dict[str, Any]:
    last, covered = last_run(db, actor), review_run(db, actor)
    rows = _master_rows(db, actor, covered)
    open_counts = {
        "value_maps_without_target": _open_value_maps(db, actor),
        "required_fields": rows["open_fields"],
    }
    return {
        "last_run": None if last is None else {**run_summary(db, last), "tables": _tables(last)},
        "review_run_id": covered.id if covered else None,
        "masters": rows["masters"],
        "inactive": rows["inactive"],
        "to_fill": rows["to_fill"],
        # The lists stop at MAX_LISTED rows (review #41 F3): the totals and flags say so.
        "inactive_total": rows["inactive_total"],
        "to_fill_total": rows["to_fill_total"],
        "truncated": {
            "inactive": len(rows["inactive"]) < rows["inactive_total"],
            "to_fill": len(rows["to_fill"]) < rows["to_fill_total"],
        },
        "value_maps": _value_map_summary(db, actor),
        "seeded": _seeded(db, actor),
        "signoff": _signoff_state(db, actor, open_counts, covered),
    }


def review_version(db: Session, actor: Actor, payload: dict[str, Any]) -> str:
    """A digest of everything the review shows: the payload and every value-map row with its
    version and target. It changes with a value-map change, a new run, a sign-off or a clear, so a
    sign-off sent from an outdated review is refused (inv#11)."""
    entries = db.execute(
        _value_maps(actor)
        .with_only_columns(
            MigrationValueMap.id,
            MigrationValueMap.version,
            MigrationValueMap.target_id,
            MigrationValueMap.not_a_value,
        )
        .order_by(MigrationValueMap.id)
    ).all()
    material = json.dumps([payload, [list(e) for e in entries]], sort_keys=True, default=str)
    return hashlib.sha256(material.encode()).hexdigest()[:32]


def build_review(db: Session, actor: Actor) -> dict[str, Any]:
    payload = _payload(db, actor)
    return {**payload, "version": review_version(db, actor, payload)}


def sign_off(db: Session, actor: Actor, run_id: int, version: str | None) -> dict[str, Any]:
    """Record who signed the review off and when, for the latest completed trial or final run.

    It takes the organisation's run lock (``engine.LOCK_NAMESPACE``) for its transaction: a sign-off
    is refused while a run is in progress, so a run never finishes over a sign-off made during its
    last step, and two sign-offs are taken one at a time (review #41 F2). The lock is
    transaction-level (``pg_try_advisory_xact_lock``): PostgreSQL releases it at the request's
    commit or rollback on the same connection, so it can never be left on a pooled connection
    (Verify D1). The unique index ``uq_master_review_signoff_active`` backs it up."""
    take_review_lock(db, actor)
    return _sign_off_locked(db, actor, run_id, version)


def _sign_off_locked(db: Session, actor: Actor, run_id: int, version: str | None) -> dict[str, Any]:
    run = ensure_visible(db.get(MigrationRun, run_id), actor)
    if not version:
        raise AppError(
            "The review version is missing. Reload the review and try again.",
            code="version_required",
            field="review_version",
            status_code=422,
        )
    if version != build_review(db, actor)["version"]:
        raise Conflict(
            "The review changed since you opened it. Reload it and try again.", code="stale_record"
        )
    covered = review_run(db, actor)
    if covered is None or covered.id != run.id:
        raise Conflict(
            "Only the latest completed trial or final run can be signed off.", code="run_not_reviewable"
        )
    if db.scalar(
        scoped(select(MasterReviewSignoff.id), MasterReviewSignoff, actor)
        .where(MasterReviewSignoff.is_active.is_(True))
        .limit(1)
    ):
        raise Conflict("The master review is already signed off.", code="already_signed_off")
    rows = _master_rows(db, actor, covered)
    open_counts = {
        "value_maps_without_target": _open_value_maps(db, actor),
        "required_fields": rows["open_fields"],
    }
    if any(open_counts.values()):
        raise Conflict(
            "The master review is not complete: "
            f"{open_counts['value_maps_without_target']} value map entries without a value, "
            f"{open_counts['required_fields']} required fields to fill.",
            code="review_incomplete",
        )
    assert actor.user_id is not None
    record = MasterReviewSignoff(
        organisation_id=actor.organisation_id,
        run_id=run.id,
        signed_by=actor.user_id,
        signed_at=datetime.now(UTC),
    )
    try:
        with db.begin_nested():  # a sign-off committed by another request since the check above
            db.add(record)
            db.flush()
    except IntegrityError:
        raise Conflict("The master review is already signed off.", code="already_signed_off") from None
    return _signoff_state(db, actor, open_counts, covered)
