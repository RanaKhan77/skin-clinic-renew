"""F-07-T3 (task #73): the reception intake checklist loaded from the current questionnaire (PRD #70
req. 10; Master PRD F-07-T03; REQ-ASM-007, REQ-ASM-010, D-27, §9.13.9; tech spec #70 §Architecture,
the migration loader with step 2a, decision 5; §Testing T3; AC1 to AC5).

Every source is the invented ``sqlite3`` copy of the old table structure (tests/migration/fake_source)
with 25 invented questions and invented past answers; no test reads the clinic's data, connects to SQL
Server or to any copy of the current application.
"""

import hashlib
import json
import logging
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select

from app.core.permissions import PERMISSIONS
from app.core.request_context import Actor
from app.devdata.synthetic import Synthetic
from app.modules.assessments.models import Assessment
from app.modules.checklists import rules
from app.modules.checklists import service as checklists
from app.modules.checklists.models import (
    ChecklistOption,
    ChecklistQuestion,
    ChecklistTemplate,
    ChecklistTemplateVersion,
)
from app.modules.checklists.schemas import CreateIn, SaveIn
from app.modules.migration import columns as colreg
from app.modules.migration import engine
from app.modules.migration.loaders import LOAD_ORDER, archive_only, clinical, questionnaire
from app.modules.migration.models import MigrationMap
from app.modules.migration.source import SqliteReader
from app.modules.patients.models import Patient
from tests.conftest import sign_in
from tests.migration import fake_source
from tests.migration.fake_source import (
    FREE_TEXT_SENTINEL,
    LONG_VALUE,
    PATIENT_SENTINEL,
    Q_CAPPED,
    Q_DESCRIPTIVE,
    Q_EMPTY_TEXT,
    Q_LONG,
    Q_MERGED,
    Q_NO_ANSWERS,
    Q_UNKNOWN,
    QUESTIONNAIRE,
    QUESTIONNAIRE_ANSWERS,
    QUESTIONNAIRE_ROWS,
)
from tests.test_migration_review import _complete, _review, _sign

QUESTIONNAIRE_TABLE = "Tbl_Questionnaire"
ANSWERS_TABLE = "Tbl_QuestionnaireAnswers"


class RecordingReader(SqliteReader):
    """The invented source, keeping every statement it runs and every value it returns, so a test can
    show what was (and was not) read."""

    def __init__(self, path: str) -> None:
        super().__init__(path)
        self.statements: list[str] = []
        self.returned: list[Any] = []

    def _cursor_execute(self, sql: str, params: tuple[Any, ...]) -> list[tuple[Any, ...]]:
        self.statements.append(sql)
        rows = super()._cursor_execute(sql, params)
        self.returned += [v for r in rows for v in r]
        return rows


def _build(tmp_path: Path, name: str = "source.db", **tables: list[dict[str, Any]]) -> Path:
    return fake_source.build(tmp_path / name, rows={**QUESTIONNAIRE, **tables})


@pytest.fixture
def source(tmp_path: Path) -> Path:
    return _build(tmp_path)


def _run(db, world, path: Path, *, kind: str = "trial") -> tuple[Any, list[RecordingReader]]:
    readers: list[RecordingReader] = []

    def factory() -> RecordingReader:
        reader = RecordingReader(str(path))
        readers.append(reader)
        return reader

    run = engine.run_migration(
        db,
        organisation_id=world.organisation.id,
        operator_id=world.users["admin"].id,
        kind=kind,
        reader_factory=factory,
    )
    assert run.status in ("succeeded", "rolled_back"), run.stop_reason
    return run, readers


def _admin(world) -> Actor:
    return Actor(
        user_id=world.users["admin"].id,
        organisation_id=world.organisation.id,
        branch_ids=frozenset(b.id for b in world.branches),
        all_branches=True,
        permissions=frozenset(PERMISSIONS),
    )


def _templates(db, world) -> list[ChecklistTemplate]:
    return list(
        db.scalars(
            select(ChecklistTemplate).where(ChecklistTemplate.organisation_id == world.organisation.id)
        )
    )


def _versions(db, template_id: int) -> list[ChecklistTemplateVersion]:
    return list(
        db.scalars(
            select(ChecklistTemplateVersion)
            .where(ChecklistTemplateVersion.template_id == template_id)
            .order_by(ChecklistTemplateVersion.number)
        )
    )


def _questions(db, version_id: int) -> list[ChecklistQuestion]:
    return list(
        db.scalars(
            select(ChecklistQuestion)
            .where(ChecklistQuestion.template_version_id == version_id)
            .order_by(ChecklistQuestion.sort_order, ChecklistQuestion.id)
        )
    )


def _labels(db, question_id: int, *, active_only: bool = False) -> list[str]:
    query = select(ChecklistOption.label).where(ChecklistOption.question_id == question_id)
    if active_only:
        query = query.where(ChecklistOption.is_active.is_(True))
    return list(db.scalars(query.order_by(ChecklistOption.sort_order, ChecklistOption.id)))


def _version_1(db, world) -> tuple[ChecklistTemplate, ChecklistTemplateVersion, dict[str, ChecklistQuestion]]:
    [template] = _templates(db, world)
    version = _versions(db, template.id)[0]
    by_qid = {q.legacy_id: q for q in _questions(db, version.id) if q.legacy_id is not None}
    return template, version, by_qid


def _issues(run, rule: str) -> list[dict[str, Any]]:
    return [i for i in run.issues if i["rule"] == rule]


def _issue_keys(run, rule: str) -> set[str]:
    return {i["legacy_id"] for i in _issues(run, rule)}


def _use_version(db, world, version_id: int) -> None:
    """Make the version used: an assessment (a migrated one, which needs no visit) points to it."""
    branch = world.branches[0]
    patient = Patient(
        organisation_id=world.organisation.id,
        branch_id=branch.id,
        patient_number="INV-T3-0001",
        full_name="Invented Patient T3",
        mobile="+910000000073",
    )
    db.add(patient)
    db.flush()
    db.add(
        Assessment(
            organisation_id=world.organisation.id,
            branch_id=branch.id,
            patient_id=patient.id,
            template_version_id=version_id,
            origin="migration",
        )
    )
    db.flush()


def _edit(db, world, template_id: int, change) -> dict[str, Any]:
    """Save the current version as the administrator would on Settings › Checklists: the whole version,
    with ``change`` applied to its questions (a list of dictionaries in the save's shape)."""
    actor = _admin(world)
    current = checklists.detail(db, actor, template_id)["current"]
    questions = [
        {
            "question_key": q["question_key"],
            "text": q["text"],
            "kind": q["kind"],
            "required": q["required"],
            "is_active": q["is_active"],
            "options": [
                {"option_key": o["option_key"], "label": o["label"], "is_active": o["is_active"]}
                for o in q["options"]
            ],
        }
        for q in current["questions"]
    ]
    change(questions)
    body = SaveIn.model_validate({"version": current["version"], "questions": questions})
    result = checklists.save_current(db, actor, template_id, body)
    db.flush()
    return result


def _db_snapshot(db, world) -> str:
    org = world.organisation.id
    rows: list[Any] = []
    for model in (ChecklistTemplate, ChecklistTemplateVersion, ChecklistQuestion, ChecklistOption):
        for r in db.scalars(select(model).where(model.organisation_id == org).order_by(model.id)):
            rows.append(
                {c.name: str(getattr(r, c.key)) for c in model.__table__.columns if c.name != "updated_at"}
            )
    return json.dumps(rows, sort_keys=True)


# --- The registry, the waiting list and the load order (column homes) ------------------------------------


def test_the_questionnaire_has_column_homes_and_no_longer_waits():
    homes = colreg.dispositions(QUESTIONNAIRE_TABLE)
    assert {c: d.kind for c, d in homes.items()} == {"qid": "mapped", "question": "mapped", "type": "mapped"}
    assert homes["qid"].note.startswith("checklist_question.legacy_id")
    assert homes["question"].note.startswith("checklist_question.text")
    assert homes["type"].note.startswith("checklist_question.kind")
    assert colreg.key_columns(QUESTIONNAIRE_TABLE) == ("qid",)
    assert QUESTIONNAIRE_TABLE not in {t for t, _ in archive_only.WAITING}
    # Only the question key and the answer value of the answers table may be read (F-22 loads it).
    assert colreg.readable(ANSWERS_TABLE, questionnaire.ANSWER_KEY)
    assert colreg.readable(ANSWERS_TABLE, questionnaire.ANSWER_VALUE)
    assert not colreg.readable(ANSWERS_TABLE, "patientid")
    assert colreg.dispositions(ANSWERS_TABLE) == {}  # not an A.1 table: never archived or loaded by F-05


def test_the_section_runs_after_the_clinical_masters():
    names = [s.name for s in LOAD_ORDER]
    assert questionnaire.SECTION in LOAD_ORDER
    assert names.index(questionnaire.SECTION.name) == names.index(clinical.SECTION.name) + 1


# --- AC1: version 1 from the questionnaire, options from the past answers --------------------------------


def test_the_25_questions_become_version_1_with_legacy_ids_kinds_and_order(db, world, source):
    run, _ = _run(db, world, source)
    [template] = _templates(db, world)
    assert (template.use, template.name, template.is_active) == (
        rules.RECEPTION_INTAKE,
        "Reception intake",
        True,
    )
    [version] = _versions(db, template.id)
    assert version.number == 1
    questions = _questions(db, version.id)
    assert len(questions) == 25
    # The order of the keys, read as numbers (the source holds them in text order).
    assert [q.legacy_id for q in questions] == [
        str(k) for k in sorted(int(r["qid"]) for r in QUESTIONNAIRE_ROWS)
    ]
    assert [q.sort_order for q in questions] == list(range(1, 26))
    assert all(
        q.legacy_table == QUESTIONNAIRE_TABLE and q.legacy_source == engine.LEGACY_SOURCE for q in questions
    )
    assert len({q.question_key for q in questions}) == 25
    kinds = {q.legacy_id: q.kind for q in questions}
    assert sum(k == rules.SINGLE_CHOICE for k in kinds.values()) == 17
    assert sum(k == rules.FREE_TEXT for k in kinds.values()) == 8
    assert kinds[str(Q_DESCRIPTIVE)] == rules.FREE_TEXT and kinds[str(Q_UNKNOWN)] == rules.FREE_TEXT
    assert not any(q.required for q in questions)
    by_qid = {q.legacy_id: q for q in questions}
    assert by_qid["1"].text == "Invented choice question 1?" and by_qid["1"].is_active
    empty = by_qid[str(Q_EMPTY_TEXT)]
    assert (empty.text, empty.is_active, empty.kind) == ("(missing question)", False, rules.SINGLE_CHOICE)
    assert _issue_keys(run, "question_text_missing") == {str(Q_EMPTY_TEXT)}
    assert _issue_keys(run, "question_type_unknown") == {str(Q_UNKNOWN)}
    assert run.counts["tables"][QUESTIONNAIRE_TABLE]["added"] == 25
    assert "waiting_F-07" not in run.counts["tables"][QUESTIONNAIRE_TABLE]
    # Every question is found again through migration_map, so F-22 can load the answers against it.
    for q in questions:
        assert (
            engine.resolve_in(
                db, world.organisation.id, QUESTIONNAIRE_TABLE, q.legacy_id, "checklist_question"
            )
            == q.id
        )
    assert run.masters_changed


def test_choice_questions_get_their_distinct_past_answers_as_options(db, world, source):
    run, _ = _run(db, world, source)
    _, _, by_qid = _version_1(db, world)
    # Merged after trimming and case-folding (the most frequent spelling kept), alphabetical, empty skipped.
    assert _labels(db, by_qid[str(Q_MERGED)].id) == ["Invented Never", "Invented Often", "Invented Rarely"]
    assert _labels(db, by_qid["1"].id) == ["Invented Never", "Invented Often"]
    options = db.scalars(select(ChecklistOption).where(ChecklistOption.question_id == by_qid["1"].id)).all()
    assert all(o.is_active for o in options) and [
        o.sort_order for o in sorted(options, key=lambda o: o.sort_order)
    ] == [1, 2]
    # Over the 200-character cap: not loaded, listed.
    assert _labels(db, by_qid[str(Q_LONG)].id) == ["Invented Never", "Invented Often"]
    assert _issue_keys(run, "option_too_long") == {str(Q_LONG)}
    # More than 50 distinct values: the first 50 alphabetically, listed.
    capped = _labels(db, by_qid[str(Q_CAPPED)].id)
    assert len(capped) == rules.MAX_OPTIONS
    assert (
        capped[:3] == ["Invented Never", "Invented Often", "Invented Value 01"]
        and capped[-1] == "Invented Value 48"
    )
    assert _issue_keys(run, "options_capped") == {str(Q_CAPPED)}
    # No recorded answer: no options, listed (the empty-text question has none either).
    assert _labels(db, by_qid[str(Q_NO_ANSWERS)].id) == []
    assert _issue_keys(run, "question_options_missing") == {str(Q_NO_ANSWERS), str(Q_EMPTY_TEXT)}
    # Free-text questions never get options.
    assert _labels(db, by_qid[str(Q_DESCRIPTIVE)].id) == [] and _labels(db, by_qid[str(Q_UNKNOWN)].id) == []
    assert run.counts["tables"][ANSWERS_TABLE]["option_added"] == sum(
        len(_labels(db, q.id)) for q in by_qid.values()
    )


# --- AC1b: data minimisation ---------------------------------------------------------------------------


def test_only_the_question_key_and_value_of_choice_answers_are_read(db, world, source):
    _, [reader] = _run(db, world, source)
    reads = [cols for table, cols in reader.selects if table == ANSWERS_TABLE]
    assert reads, "the answers table was not read"
    read_columns = {c.replace("DISTINCT ", "").lower() for cols in reads for c in cols}
    assert read_columns == {questionnaire.ANSWER_KEY, questionnaire.ANSWER_VALUE}
    answer_sql = [
        s for s in reader.statements if f"[{ANSWERS_TABLE}]" in s and "COUNT(*) FROM" in s and "WHERE" in s
    ]
    assert answer_sql and all("patientid" not in s.lower() and "[id]" not in s.lower() for s in answer_sql)
    returned = json.dumps([str(v) for v in reader.returned])
    assert FREE_TEXT_SENTINEL not in returned  # a free-text answer is never read
    assert PATIENT_SENTINEL not in returned  # nor a patient column


def test_no_question_text_or_answer_value_reaches_a_report_issue_or_log(db, world, source, caplog):
    caplog.set_level(logging.DEBUG)
    run, _ = _run(db, world, source)
    dump = json.dumps([run.counts, run.issues, run.stop_reason]) + caplog.text
    texts = {r["question"] for r in QUESTIONNAIRE_ROWS if r["question"]}
    values = {
        str(a["answer"]).strip() for a in QUESTIONNAIRE_ANSWERS if a["answer"] and str(a["answer"]).strip()
    }
    assert not [t for t in texts if t in dump]
    assert not [v for v in values | {LONG_VALUE} if v in dump]
    assert FREE_TEXT_SENTINEL not in dump and PATIENT_SENTINEL not in dump
    ours = json.dumps([i for i in run.issues if i["table"] in (QUESTIONNAIRE_TABLE, ANSWERS_TABLE)])
    assert "invented" not in ours.casefold()
    keys = db.scalars(
        select(MigrationMap.legacy_key).where(
            MigrationMap.organisation_id == world.organisation.id,
            MigrationMap.legacy_table.in_((QUESTIONNAIRE_TABLE, ANSWERS_TABLE)),
        )
    )
    assert not [k for k in keys if "invented" in k.casefold()]  # the option map holds digests, not values


# --- AC2: repeat runs (inv#24) ----------------------------------------------------------------------------


def test_a_repeat_run_keeps_what_the_administrator_edited(db, world, source):
    _run(db, world, source)
    template, version, by_qid = _version_1(db, world)
    first_key = by_qid["1"].question_key

    def change(questions: list[dict[str, Any]]) -> None:
        q1 = next(q for q in questions if q["question_key"] == first_key)
        q1["text"], q1["kind"], q1["required"] = "Invented edited question?", rules.MULTIPLE_CHOICE, True
        q1["options"][0]["label"] = "Invented edited option"
        q1["options"][1]["is_active"] = False
        q1["options"].append({"label": "Invented admin option"})
        free = next(q for q in questions if q["text"] == f"Invented free-text question {Q_DESCRIPTIVE}?")
        free["kind"], free["options"] = rules.YES_NO, []
        merged = next(q for q in questions if q["text"] == f"Invented choice question {Q_MERGED}?")
        merged["is_active"] = False

    assert _edit(db, world, template.id, change)["created"] is False  # unused: edited in place
    before = _db_snapshot(db, world)
    run, _ = _run(db, world, source)
    assert _db_snapshot(db, world) == before
    assert run.counts["tables"][QUESTIONNAIRE_TABLE].get("kept") == 25
    assert not run.counts["tables"][QUESTIONNAIRE_TABLE].get("added")
    assert not run.counts["tables"].get(ANSWERS_TABLE, {}).get("option_added")
    assert not run.masters_changed
    q1 = db.get(ChecklistQuestion, by_qid["1"].id)
    assert (q1.text, q1.kind, q1.required) == ("Invented edited question?", rules.MULTIPLE_CHOICE, True)
    assert _labels(db, q1.id) == ["Invented edited option", "Invented Often", "Invented admin option"]


def test_a_new_question_is_added_while_version_1_is_unused_and_listed_once_used(db, world, tmp_path):
    _run(db, world, _build(tmp_path, "one.db"))
    extra = {"qid": 99, "question": "Invented new choice question?", "type": "Selective"}
    answers = [
        *QUESTIONNAIRE_ANSWERS,
        {"id": 9001, "patientid": PATIENT_SENTINEL, "qid": 99, "answer": "Invented Maybe", "addedby": 7},
    ]
    second = _build(
        tmp_path, "two.db", Tbl_Questionnaire=[*QUESTIONNAIRE_ROWS, extra], Tbl_QuestionnaireAnswers=answers
    )
    run, _ = _run(db, world, second)
    template, version, by_qid = _version_1(db, world)
    assert run.counts["tables"][QUESTIONNAIRE_TABLE]["added"] == 1
    assert run.counts["tables"][QUESTIONNAIRE_TABLE]["kept"] == 25
    new = by_qid["99"]
    assert new.sort_order == 26 and new.kind == rules.SINGLE_CHOICE and new.is_active
    assert _labels(db, new.id) == ["Invented Maybe"]
    assert run.masters_changed

    _use_version(db, world, version.id)
    extra_2 = {"qid": 98, "question": "Invented later question?", "type": "descriptive"}
    third = _build(
        tmp_path,
        "three.db",
        Tbl_Questionnaire=[*QUESTIONNAIRE_ROWS, extra, extra_2],
        Tbl_QuestionnaireAnswers=answers,
    )
    before = _db_snapshot(db, world)
    run, _ = _run(db, world, third)
    assert _db_snapshot(db, world) == before
    assert run.counts["tables"][QUESTIONNAIRE_TABLE]["not_added_template_in_use"] == 1
    assert _issue_keys(run, "not_added_template_in_use") == {"98"}
    # The values beyond the 50-option cap stay capped, not "in use".
    assert _issue_keys(run, "options_capped") == {str(Q_CAPPED)}
    assert "98" not in _version_1(db, world)[2] and not run.masters_changed


# --- AC4: a new answer value on a repeat run, and the master review ---------------------------------------


def test_a_new_answer_value_becomes_an_option_only_while_version_1_is_unused(db, world, tmp_path):
    _run(db, world, _build(tmp_path, "one.db"))
    more = [
        *QUESTIONNAIRE_ANSWERS,
        {"id": 9001, "patientid": PATIENT_SENTINEL, "qid": 1, "answer": "Invented Sometimes", "addedby": 7},
    ]
    run, _ = _run(db, world, _build(tmp_path, "two.db", Tbl_QuestionnaireAnswers=more))
    _, version, by_qid = _version_1(db, world)
    assert _labels(db, by_qid["1"].id) == ["Invented Never", "Invented Often", "Invented Sometimes"]
    assert run.counts["tables"][ANSWERS_TABLE]["option_added"] == 1 and run.masters_changed

    _use_version(db, world, version.id)
    later = [
        *more,
        {"id": 9002, "patientid": PATIENT_SENTINEL, "qid": 1, "answer": "Invented Daily", "addedby": 7},
    ]
    before = _db_snapshot(db, world)
    run, _ = _run(db, world, _build(tmp_path, "three.db", Tbl_QuestionnaireAnswers=later))
    assert _db_snapshot(db, world) == before
    assert run.counts["tables"][ANSWERS_TABLE]["not_added_template_in_use"] == 1
    assert ("1", "not_added_template_in_use", "options") in {
        (i["legacy_id"], i["rule"], i["field"]) for i in run.issues
    }
    assert not run.masters_changed


def test_the_master_review_lists_choice_questions_without_options_and_blocks_sign_off(
    client, db, world, source
):
    headers = sign_in(client, world.users["admin"].username)
    run, _ = _run(db, world, source)
    _complete(client, headers, db, world)
    review = _review(client, headers)
    entry = {m["key"]: m for m in review["masters"]}["reception-intake-checklist"]
    assert entry["title"] == "Reception intake checklist" and entry["loaded"] == 25
    [field] = entry["added_fields"]
    assert (field["field"], field["label"], field["required"], field["missing"]) == (
        "options",
        "Kind and options",
        True,
        1,
    )
    to_fill = [t for t in review["to_fill"] if t["master"] == "reception-intake-checklist"]
    assert [t["name"] for t in to_fill] == [f"Invented choice question {Q_NO_ANSWERS}?"]
    assert review["signoff"]["open"]["required_fields"] == 1 and not review["signoff"]["complete"]
    r = _sign(client, headers, run.id)
    assert r.status_code == 409 and r.json()["error"]["code"] == "review_incomplete"

    # The administrator enters the options on Settings › Checklists: the review can be signed off.
    template, _, by_qid = _version_1(db, world)
    key = by_qid[str(Q_NO_ANSWERS)].question_key

    def add_options(questions: list[dict[str, Any]]) -> None:
        q = next(q for q in questions if q["question_key"] == key)
        q["options"] = [{"label": "Invented First"}, {"label": "Invented Second"}]

    _edit(db, world, template.id, add_options)
    review = _review(client, headers)
    assert {m["key"]: m for m in review["masters"]}["reception-intake-checklist"]["added_fields"][0][
        "missing"
    ] == 0
    assert review["signoff"]["complete"]
    r = _sign(client, headers, run.id)
    assert r.status_code == 201, r.text


# --- AC3: the source is only read; the dry run rolls back (inv#23) ---------------------------------------


def test_the_source_is_never_written_and_every_statement_is_a_select(db, world, source):
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    _, [reader] = _run(db, world, source)
    assert reader.statements and all(s.lstrip().upper().startswith("SELECT ") for s in reader.statements)
    assert hashlib.sha256(source.read_bytes()).hexdigest() == digest


def test_a_writable_source_stops_the_run_before_the_questionnaire_is_loaded(db, world, source):
    run = engine.run_migration(
        db,
        organisation_id=world.organisation.id,
        operator_id=world.users["admin"].id,
        kind="trial",
        reader_factory=lambda: fake_source.reader(source, read_only=False),
    )
    assert run.status == "stopped"
    assert _templates(db, world) == []


def test_the_dry_run_rolls_back(db, world, source):
    run, _ = _run(db, world, source, kind="dry")
    assert run.status == "rolled_back"
    assert run.counts["tables"][QUESTIONNAIRE_TABLE]["added"] == 25  # what it would have done
    assert _templates(db, world) == []
    count = db.scalar(
        select(func.count())
        .select_from(ChecklistQuestion)
        .where(ChecklistQuestion.organisation_id == world.organisation.id)
    )
    assert count == 0


# --- The template the questions go to ------------------------------------------------------------------


def test_an_empty_reception_intake_template_receives_the_questions(db, world, source):
    made = checklists.create(db, _admin(world), CreateIn(name="Invented Intake", use=rules.RECEPTION_INTAKE))
    db.flush()
    _run(db, world, source)
    [template] = _templates(db, world)
    assert template.id == made["template"]["id"] and template.name == "Invented Intake"
    [version] = _versions(db, template.id)
    assert len(_questions(db, version.id)) == 25


def test_a_template_the_administrator_already_filled_is_not_loaded_into(db, world, source):
    Synthetic(db, seed=74).checklists(world)
    [template] = _templates(db, world)
    before = _db_snapshot(db, world)
    run, _ = _run(db, world, source)
    assert _db_snapshot(db, world) == before
    assert _issues(run, "checklist_template_exists")
    assert run.counts["tables"][QUESTIONNAIRE_TABLE]["not_added_template_exists"] == 25
    assert [t.id for t in _templates(db, world)] == [template.id]


def test_an_answers_table_without_the_expected_columns_is_listed_not_a_stop(db, world, tmp_path):
    path = _build(tmp_path, Tbl_QuestionnaireAnswers=[{"id": 1, "patientid": PATIENT_SENTINEL}])
    run, _ = _run(db, world, path)
    assert run.status == "succeeded"
    assert {i["field"] for i in _issues(run, "questionnaire_answers_column_missing")} == {
        questionnaire.ANSWER_KEY,
        questionnaire.ANSWER_VALUE,
    }
    _, _, by_qid = _version_1(db, world)
    assert len(by_qid) == 25 and _labels(db, by_qid["1"].id) == []
