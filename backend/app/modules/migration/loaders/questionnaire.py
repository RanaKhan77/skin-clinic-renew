"""The reception intake checklist from the current questionnaire (F-07-T3; Master PRD F-07-T03, A.1
9.13.9; PRD #70 req. 10; REQ-ASM-007, REQ-ASM-010, D-27; tech spec #70 §Architecture, the migration
loader, Open architecture decision 5).

``Tbl_Questionnaire`` becomes version 1 of the organisation's reception-intake checklist template:

1. Version 1 is found through ``migration_map`` (``Tbl_Questionnaire``, key ``@template``; ``@`` never
   occurs in a ``qid``). The first run uses the organisation's active reception-intake template when
   it has no question and no used version (an empty template made in development), else creates the
   template "Reception intake" with version 1. A template the administrator already filled is never
   loaded into: every row is counted ``not_added_template_exists`` and the template is listed.
2. The rows are read in the order of their keys (numbers before text). A ``qid`` not yet mapped is
   added at the end of version 1 while version 1 is unused (``added``): its text (an empty one loads
   as "(missing question)", inactive, listed ``question_text_missing``), its kind from the type
   (``Selective`` -> single choice, ``descriptive`` -> free text, anything else -> free text listed
   ``question_type_unknown``), not required, a new key, and its legacy id. Once version 1 is used, it
   is counted and listed ``not_added_template_in_use``.
3. Options from past answers (decision 5): for each choice question of a ``Selective`` row, the
   distinct answer values recorded for its ``qid`` in ``Tbl_QuestionnaireAnswers`` are read, for those
   keys only (``SourceReader.distinct_for_keys``: the question key and the value column, never a
   patient, visit or user column, never a free-text question's answer). Values are trimmed with inner
   spaces collapsed; empty values are skipped; values equal after case-folding are one option, shown
   in the spelling the most rows carry (ties: the first in text order). The options are added in
   alphabetical order; a value over the 200-character cap is listed ``option_too_long``; values
   beyond 50 options per question (the options already there included) are listed ``options_capped``
   on every run that meets them. A choice question with no active
   option is listed ``question_options_missing`` (the master review blocks the sign-off until the
   clinic enters some, ``review.py``).
4. Repeat runs (inv#24): a ``qid`` already mapped is never updated (``kept``), whatever the
   administrator changed; an option already loaded is found by a digest of its value in
   ``migration_map`` and never updated. While version 1 is unused, a new distinct value is added as a
   new option (``option_added``); once used, it is counted and listed ``not_added_template_in_use``.
   Options are only added to a question that is still a choice question in version 1.
5. Anything added moves version 1's counter (an open copy on Settings › Checklists is then refused,
   inv#11) and sets ``ctx.masters_changed``, so an earlier sign-off is cleared.

The source is only read (inv#23). Counts, issues and log lines hold table names, legacy keys, ids,
rule codes and counts only: never a question text or an answer value (REQ-MIG-110, inv#21); the
option map holds a digest of the value, not the value.
"""

import hashlib
from collections import Counter
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select

from app.modules.checklists import rules
from app.modules.checklists.models import (
    ChecklistOption,
    ChecklistQuestion,
    ChecklistTemplate,
    ChecklistTemplateVersion,
)
from app.modules.checklists.service import is_used
from app.modules.migration import convert
from app.modules.migration.engine import LEGACY_SOURCE, RunContext, RunStopped, Section, resolve
from app.modules.migration.loaders.common import read_rows
from app.modules.migration.models import MigrationMap
from app.modules.migration.value_maps import check_readable, normalise

QUESTIONNAIRE = "Tbl_Questionnaire"
ANSWERS = "Tbl_QuestionnaireAnswers"
# The answers table's question key and value columns (Master PRD A.2 9.14.12 names no columns; the
# names are corrected at the first real trial, EXT-36-3). A missing one is listed, not a stop.
ANSWER_KEY = "qid"
ANSWER_VALUE = "answer"

QUESTION_KEY = "qid"  # Tbl_Questionnaire's key (columns.KEYS)
TEMPLATE_KEY = "@template"
TEMPLATE_NAME = "Reception intake"
MISSING_TEXT = "(missing question)"
SOURCE_KINDS: dict[str, str] = {"selective": rules.SINGLE_CHOICE, "descriptive": rules.FREE_TEXT}
CHOICE_TYPE = "selective"
OPTION_DIGEST_LEN = 16  # hex digits of the digest that keys a loaded option in migration_map

QUESTION_TABLE = ChecklistQuestion.__tablename__
OPTION_TABLE = ChecklistOption.__tablename__
VERSION_TABLE = ChecklistTemplateVersion.__tablename__


@dataclass
class _Choice:
    """A choice question of a ``Selective`` row whose options come from the past answers."""

    raw_key: Any  # the qid as the source holds it, sent as a parameter of the answers read
    key: str
    question: ChecklistQuestion


def _key_order(item: tuple[str, dict[str, Any]]) -> tuple[int, int, str]:
    key = item[0]
    return (0, int(key), "") if key.isdigit() else (1, 0, key)


def _map(ctx: RunContext, legacy_table: str, key: str, record: Any) -> None:
    ctx.db.add(
        MigrationMap(
            organisation_id=ctx.organisation_id,
            legacy_source=LEGACY_SOURCE,
            legacy_table=legacy_table,
            legacy_key=key,
            target_table=record.__tablename__,
            target_id=record.id,
            first_run_id=ctx.run.id,
            last_run_id=ctx.run.id,
        )
    )
    ctx.db.flush()


def _locked_template(ctx: RunContext, template_id: int) -> ChecklistTemplate | None:
    """The template row locked ``FOR UPDATE`` (read afresh): the loader and a save on Settings ›
    Checklists take the template row first, then the version (``checklists.service.save_current``)."""
    return ctx.db.scalar(
        select(ChecklistTemplate)
        .where(ChecklistTemplate.id == template_id, ChecklistTemplate.organisation_id == ctx.organisation_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def _locked_version(ctx: RunContext, version_id: int) -> ChecklistTemplateVersion | None:
    return ctx.db.scalar(
        select(ChecklistTemplateVersion)
        .where(ChecklistTemplateVersion.id == version_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def _version_1(ctx: RunContext) -> ChecklistTemplateVersion | None:
    """Version 1 of the reception-intake template the questionnaire loads into, locked; None when the
    organisation's template was filled by the administrator (listed)."""
    db = ctx.db
    found = resolve(ctx, QUESTIONNAIRE, TEMPLATE_KEY, VERSION_TABLE)
    if found is not None:
        version = db.get(ChecklistTemplateVersion, found)
        if version is None or version.organisation_id != ctx.organisation_id:
            raise RunStopped(f"migration_map points to a missing {VERSION_TABLE} record {found}.")
        _locked_template(ctx, version.template_id)
        return _locked_version(ctx, version.id)
    existing = db.scalar(
        select(ChecklistTemplate.id).where(
            ChecklistTemplate.organisation_id == ctx.organisation_id,
            ChecklistTemplate.use == rules.RECEPTION_INTAKE,
            ChecklistTemplate.is_active.is_(True),
        )
    )
    if existing is not None:
        template = _locked_template(ctx, existing)
        assert template is not None
        versions = list(
            db.scalars(
                select(ChecklistTemplateVersion)
                .where(ChecklistTemplateVersion.template_id == template.id)
                .order_by(ChecklistTemplateVersion.number)
                .with_for_update()
            )
        )
        has_questions = db.scalar(
            select(func.count())
            .select_from(ChecklistQuestion)
            .where(ChecklistQuestion.template_version_id.in_([v.id for v in versions]))
        )
        if len(versions) != 1 or has_questions or is_used(db, versions[0].id):
            ctx.issue(
                QUESTIONNAIRE,
                None,
                "checklist_template_exists",
                target_table=ChecklistTemplate.__tablename__,
                target_id=template.id,
            )
            return None
        version = versions[0]
    else:
        template = ChecklistTemplate(
            organisation_id=ctx.organisation_id, name=TEMPLATE_NAME, use=rules.RECEPTION_INTAKE
        )
        db.add(template)
        db.flush()
        version = ChecklistTemplateVersion(
            organisation_id=ctx.organisation_id, template_id=template.id, number=1
        )
        db.add(version)
        db.flush()
    _map(ctx, QUESTIONNAIRE, TEMPLATE_KEY, version)
    ctx.masters_changed = True
    return version


def _kind(ctx: RunContext, key: str, value: Any) -> tuple[str, bool]:
    """The question kind of a source type and whether its answers give options (``Selective``)."""
    found = normalise(value)
    kind = SOURCE_KINDS.get(found)
    if kind is None:
        ctx.issue(QUESTIONNAIRE, key, "question_type_unknown", field="kind", target_table=QUESTION_TABLE)
        return rules.FREE_TEXT, False
    return kind, found == CHOICE_TYPE


def _add_question(
    ctx: RunContext, version: ChecklistTemplateVersion, key: str, row: dict[str, Any], sort_order: int
) -> tuple[ChecklistQuestion, bool]:
    text = convert.text(row.get("question"))
    active = True
    if text is None:
        text, active = MISSING_TEXT, False
        ctx.issue(QUESTIONNAIRE, key, "question_text_missing", field="text", target_table=QUESTION_TABLE)
    elif len(text) > rules.QUESTION_TEXT_MAX:
        text = text[: rules.QUESTION_TEXT_MAX]
        ctx.issue(QUESTIONNAIRE, key, "too_long", field="text", target_table=QUESTION_TABLE)
    kind, choice = _kind(ctx, key, row.get("type"))
    question = ChecklistQuestion(
        organisation_id=ctx.organisation_id,
        template_version_id=version.id,
        text=text,
        kind=kind,
        required=False,
        is_active=active,
        sort_order=sort_order,
        legacy_source=LEGACY_SOURCE,
        legacy_table=QUESTIONNAIRE,
        legacy_id=key,
    )
    ctx.db.add(question)
    ctx.db.flush()
    _map(ctx, QUESTIONNAIRE, key, question)
    ctx.count(QUESTIONNAIRE, "added")
    return question, choice


def _answer_values(ctx: RunContext, choices: list[_Choice]) -> dict[str, list[tuple[Any, int]]]:
    """Question key -> the distinct answer values recorded for it with their row counts, read for the
    choice questions' keys only."""
    if not choices:
        return {}
    name = {t.lower(): t for t in ctx.reader.tables()}.get(ANSWERS.lower())
    if name is None:
        ctx.issue(ANSWERS, None, "questionnaire_answers_table_missing")
        return {}
    present = {c.lower() for c in ctx.reader.columns(name)}
    missing = [c for c in (ANSWER_KEY, ANSWER_VALUE) if c not in present]
    for column in missing:
        ctx.issue(ANSWERS, None, "questionnaire_answers_column_missing", field=column)
    if missing:
        return {}
    check_readable(ANSWERS, ANSWER_KEY, ANSWER_VALUE)
    found: dict[str, list[tuple[Any, int]]] = {}
    for key, value, rows in ctx.reader.distinct_for_keys(
        name, ANSWER_KEY, ANSWER_VALUE, [c.raw_key for c in choices]
    ):
        if key is not None:
            found.setdefault(str(key).strip(), []).append((value, rows))
    return found


def _distinct_labels(ctx: RunContext, key: str, values: list[tuple[Any, int]]) -> list[tuple[str, str]]:
    """(normalised value, label) of the distinct usable values, alphabetical; an over-long value is
    listed and left out."""
    spellings: dict[str, Counter[str]] = {}
    for value, rows in values:
        text = convert.text(value)
        if text is None:
            continue
        label = " ".join(text.split())
        spellings.setdefault(label.casefold(), Counter())[label] += rows
    found: list[tuple[str, str]] = []
    too_long = False
    for norm, counts in spellings.items():
        label = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[0][0]
        if len(label) > rules.OPTION_LABEL_MAX:
            too_long = True
            continue
        found.append((norm, label))
    if too_long:
        ctx.issue(QUESTIONNAIRE, key, "option_too_long", field="options", target_table=OPTION_TABLE)
    return sorted(found, key=lambda item: (item[0], item[1]))


def _option_key(key: str, norm: str) -> str:
    return f"{key}#{hashlib.sha256(norm.encode()).hexdigest()[:OPTION_DIGEST_LEN]}"


def _load_options(ctx: RunContext, choice: _Choice, values: list[tuple[Any, int]], used: bool) -> bool:
    """Add the new distinct values of one choice question as options; True when any was added."""
    db, question, key = ctx.db, choice.question, choice.key
    new: list[tuple[str, str]] = []
    for norm, label in _distinct_labels(ctx, key, values):
        option_key = _option_key(key, norm)
        if resolve(ctx, ANSWERS, option_key, OPTION_TABLE) is None:
            new.append((option_key, label))
        else:
            ctx.count(ANSWERS, "option_kept")  # loaded by an earlier run: never updated (inv#24)
    added = False
    existing = list(
        db.scalars(select(ChecklistOption.sort_order).where(ChecklistOption.question_id == question.id))
    )
    room = max(rules.MAX_OPTIONS - len(existing), 0)
    if len(new) > room:  # beyond the cap whether or not the version is used
        ctx.issue(QUESTIONNAIRE, key, "options_capped", field="options", target_table=OPTION_TABLE)
        new = new[:room]
    if new and used:
        ctx.count(ANSWERS, "not_added_template_in_use", len(new))
        ctx.issue(QUESTIONNAIRE, key, "not_added_template_in_use", field="options", target_table=OPTION_TABLE)
    elif new:
        order = max(existing, default=0)
        for option_key, label in new:
            order += 1
            option = ChecklistOption(
                organisation_id=ctx.organisation_id,
                question_id=question.id,
                label=label,
                sort_order=order,
                is_active=True,
            )
            db.add(option)
            db.flush()
            _map(ctx, ANSWERS, option_key, option)
            ctx.count(ANSWERS, "option_added")
            added = True
    has_active = db.scalar(
        select(func.count())
        .select_from(ChecklistOption)
        .where(ChecklistOption.question_id == question.id, ChecklistOption.is_active.is_(True))
    )
    if not has_active:
        ctx.issue(
            QUESTIONNAIRE, key, "question_options_missing", field="options", target_table=QUESTION_TABLE
        )
    return added


def load_questionnaire(ctx: RunContext) -> None:
    rows = sorted(read_rows(ctx, QUESTIONNAIRE), key=_key_order)
    if not rows:
        return
    version = _version_1(ctx)
    if version is None:
        for _ in rows:
            ctx.count(QUESTIONNAIRE, "not_added_template_exists")
        return
    db = ctx.db
    used = is_used(db, version.id)
    order = int(
        db.scalar(
            select(func.coalesce(func.max(ChecklistQuestion.sort_order), 0)).where(
                ChecklistQuestion.template_version_id == version.id
            )
        )
        or 0
    )
    choices: list[_Choice] = []
    changed = False
    for key, row in rows:
        mapped = resolve(ctx, QUESTIONNAIRE, key, QUESTION_TABLE)
        if mapped is not None:
            ctx.count(QUESTIONNAIRE, "kept")
            question = db.get(ChecklistQuestion, mapped)
            if question is None:
                raise RunStopped(f"migration_map points to a missing {QUESTION_TABLE} record {mapped}.")
            # Options only for a question still a choice question of version 1, from a Selective row.
            if (
                normalise(row.get("type")) == CHOICE_TYPE
                and question.kind in rules.CHOICE_KINDS
                and question.template_version_id == version.id
            ):
                choices.append(_Choice(row.get(QUESTION_KEY), key, question))
            continue
        if used:
            ctx.count(QUESTIONNAIRE, "not_added_template_in_use")
            ctx.issue(QUESTIONNAIRE, key, "not_added_template_in_use", target_table=QUESTION_TABLE)
            continue
        order += 1
        question, is_choice = _add_question(ctx, version, key, row, order)
        changed = True
        if is_choice:
            choices.append(_Choice(row.get(QUESTION_KEY), key, question))
    values = _answer_values(ctx, choices)
    for choice in choices:
        changed = _load_options(ctx, choice, values.get(choice.key, []), used) or changed
    if changed:
        # The version's counter moves, so a copy open on Settings › Checklists is refused (inv#11).
        version.updated_at = func.now()
        db.flush()
        ctx.masters_changed = True


SECTION = Section("reception intake checklist", load_questionnaire)
