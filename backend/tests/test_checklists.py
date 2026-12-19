"""Checklist templates, the F-07 schema, rights and the retired setting (F-07-T1; task #71; PRD #70 req.
1, 2, 3, 11, 12, 13, 15; REQ-ASM-003, REQ-ASM-010; BR-ASM-010, BR-ASM-011; D-27; tech spec #70 §Testing
T1).

AC1 the migration (ten tables, keys, indexes, constraints, the key sequences, round trip, sources); AC2
a save on a used version never edits it and makes the next one, also when a fill holding the version
races the save (two real sessions), and deactivated rows stay listed on the old version; AC3 the four
codes on their routes with the decided defaults, 403 without them, another organisation's template 404,
a stale counter 409, one version per ``Idempotency-Key``; audit rows and masked free text; no DELETE
route. Every name, question, option and answer is invented (inv#8).
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, inspect, select, text
from sqlalchemy.orm import Session

from app.core.permissions import ACCESS_ATTR, DEFAULT_ROLES, MODULE_TITLES, PERMISSIONS
from app.core.ratelimit import sign_in_limiter
from app.core.request_context import Actor
from app.devdata.synthetic import Synthetic, SyntheticWorld
from app.main import create_app
from app.modules.assessments.models import (
    Assessment,
    AssessmentAnswer,
    AssessmentAnswerOption,
    AssessmentSelection,
    AssessmentVersion,
)
from app.modules.audit.models import AuditLog
from app.modules.audit.service import MASK
from app.modules.checklists.models import (
    ChecklistOption,
    ChecklistQuestion,
    ChecklistTemplate,
    ChecklistTemplateVersion,
)
from app.modules.masters.models.clinical import AreaOfConcern, Concern
from app.modules.masters.models.doctors import Doctor
from app.modules.org.models import Branch, Organisation
from app.modules.patients.models import Patient, Visit
from tests.appointments_support import doctor, error, ok, patient
from tests.conftest import BACKEND, PASSWORD, TEST_URI, sign_in
from tests.journeys_support import own_session, race

API = "/api/v1"
C = f"{API}/checklists"
SECRET_ANSWER = "Invented answer Quorvella 5581"  # must never reach the activity history
SECRET_OBSERVATION = "Invented observation Tazmerin 7713"

TABLES = (
    "concern",
    "area_of_concern",
    "checklist_template",
    "checklist_template_version",
    "checklist_question",
    "checklist_option",
    "assessment",
    "assessment_version",
    "assessment_selection",
    "assessment_answer",
    "assessment_answer_option",
)
BRANCH_TABLES = (
    "assessment",
    "assessment_version",
    "assessment_selection",
    "assessment_answer",
    "assessment_answer_option",
)

CODES = {
    "assessments.view": ("admin", "manager", "reception", "doctor", "procedure_staff"),
    "assessments.fill": ("admin", "reception", "doctor"),
    "assessments.update": ("admin", "doctor"),
    "checklists.manage": ("admin",),
}
READ = ("any_permission", ("checklists.manage", "admin.settings.view"))
WRITE = ("permission", "checklists.manage")
ROUTES = {
    ("GET", "/checklists"): READ,
    ("GET", "/checklists/{template_id}"): READ,
    ("GET", "/checklists/{template_id}/versions/{number}"): READ,
    ("POST", "/checklists"): WRITE,
    ("PATCH", "/checklists/{template_id}"): WRITE,
    ("PUT", "/checklists/{template_id}/versions/current"): WRITE,
}


def key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


@dataclass
class World:
    client: TestClient
    db: Session
    world: SyntheticWorld
    admin: dict[str, str]
    users: dict[str, dict[str, str]]

    @property
    def org(self) -> int:
        return self.world.organisation.id

    def create(self, headers: dict[str, str] | None = None, idem: dict[str, str] | None = None, **body: Any):
        values = {"name": "Invented Intake", "use": "reception_intake", **body}
        return self.client.post(C, json=values, headers={**(headers or self.admin), **(idem or key())})

    def created(self, **body: Any) -> dict[str, Any]:
        return ok(self.create(**body), 201)

    def detail(self, template_id: int, headers: dict[str, str] | None = None) -> dict[str, Any]:
        return ok(self.client.get(f"{C}/{template_id}", headers=headers or self.admin))

    def save(
        self,
        template_id: int,
        version: int,
        questions: list[dict[str, Any]],
        headers: dict[str, str] | None = None,
        idem: dict[str, str] | None = None,
    ):
        return self.client.put(
            f"{C}/{template_id}/versions/current",
            json={"version": version, "questions": questions},
            headers={**(headers or self.admin), **(idem or key())},
        )

    def saved(self, template_id: int, version: int, questions: list[dict[str, Any]]) -> dict[str, Any]:
        return ok(self.save(template_id, version, questions))


def payload(version: dict[str, Any]) -> list[dict[str, Any]]:
    """The save payload that lists a version's questions and options unchanged."""
    return [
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
        for q in version["questions"]
    ]


STARTING = [
    {
        "text": "Invented: what brings you here?",
        "kind": "single_choice",
        "required": True,
        "options": [{"label": "Invented acne"}, {"label": "Invented pigment"}],
    },
    {"text": "Invented: any allergies?", "kind": "free_text"},
    {"text": "Invented: taking medicines?", "kind": "yes_no"},
]


@pytest.fixture
def w(client, db, world) -> World:
    gen = Synthetic(db, seed=71)
    made = World(
        client=client, db=db, world=world, admin=sign_in(client, world.users["admin"].username), users={}
    )
    for role in ("manager", "reception", "doctor", "procedure_staff", "pharmacist"):
        user = gen.user(
            world.organisation,
            f"inv.chk.{role}",
            PASSWORD,
            roles=[world.roles[role]],
            branches=world.branches,
        )
        sign_in_limiter.reset()
        made.users[role] = sign_in(client, user.username)
    return made


def _template(w: World, questions: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """A template whose current version 1 holds ``questions`` (default ``STARTING``)."""
    made = w.created()
    tid = made["template"]["id"]
    w.saved(tid, made["current"]["version"], questions if questions is not None else STARTING)
    return w.detail(tid)


def _use(w: World, version_id: int) -> Assessment:
    """Mark a version used: an invented patient's visit gets an assessment against it, with one
    version, a selection and an answer to each of its questions (T2 builds the fill; T1 writes rows)."""
    branch = w.world.branches[0]
    doc = doctor(w.db, branch, f"Dr Invented {uuid.uuid4().hex[:6]}")
    person = patient(
        w.db,
        branch,
        "ZCK" + uuid.uuid4().hex[:6].upper(),
        "Invented Checkvale Person",
        "+91900007" + str(uuid.uuid4().int)[:4],
    )
    visit = Visit(
        organisation_id=w.org,
        branch_id=branch.id,
        patient_id=person.id,
        visit_number="OP-INV-1",
        visited_at=datetime.now(UTC),
        doctor_id=doc.id,
    )
    concern = Concern(organisation_id=w.org, name=f"Invented concern {uuid.uuid4().hex[:6]}")
    w.db.add_all([visit, concern])
    w.db.flush()
    row = Assessment(
        organisation_id=w.org,
        branch_id=branch.id,
        patient_id=person.id,
        visit_id=visit.id,
        template_version_id=version_id,
        origin="new",
    )
    w.db.add(row)
    w.db.flush()
    snapshot = AssessmentVersion(
        organisation_id=w.org,
        branch_id=branch.id,
        assessment_id=row.id,
        number=1,
        kind="filled",
        primary_concern_id=concern.id,
        observations=SECRET_OBSERVATION,
        filled_at=datetime.now(UTC),
    )
    w.db.add(snapshot)
    w.db.flush()
    w.db.add(
        AssessmentSelection(
            organisation_id=w.org,
            branch_id=branch.id,
            assessment_version_id=snapshot.id,
            kind="secondary_concern",
            concern_id=concern.id,
        )
    )
    for question in w.db.scalars(
        select(ChecklistQuestion).where(ChecklistQuestion.template_version_id == version_id)
    ):
        answer = AssessmentAnswer(
            organisation_id=w.org,
            branch_id=branch.id,
            assessment_version_id=snapshot.id,
            question_id=question.id,
        )
        if question.kind == "free_text":
            answer.text_value = SECRET_ANSWER
        elif question.kind == "yes_no":
            answer.yes_no = True
        w.db.add(answer)
        w.db.flush()
        first = w.db.scalars(
            select(ChecklistOption)
            .where(ChecklistOption.question_id == question.id)
            .order_by(ChecklistOption.id)
        ).first()
        if question.kind in ("single_choice", "multiple_choice") and first is not None:
            w.db.add(
                AssessmentAnswerOption(
                    organisation_id=w.org, branch_id=branch.id, answer_id=answer.id, option_id=first.id
                )
            )
    w.db.flush()
    return row


def _rows(db: Session, version_id: int) -> list[tuple[Any, ...]]:
    db.expire_all()
    found = []
    for q in db.scalars(
        select(ChecklistQuestion)
        .where(ChecklistQuestion.template_version_id == version_id)
        .order_by(ChecklistQuestion.id)
    ):
        options = db.scalars(
            select(ChecklistOption).where(ChecklistOption.question_id == q.id).order_by(ChecklistOption.id)
        )
        found.append(
            (
                q.id,
                q.question_key,
                q.text,
                q.kind,
                q.required,
                q.sort_order,
                q.is_active,
                q.version,
                tuple((o.id, o.option_key, o.label, o.sort_order, o.is_active, o.version) for o in options),
            )
        )
    return found


def _routes() -> list[tuple[str, str, APIRoute]]:
    found = []
    for ctx in iter_route_contexts(create_app().routes):
        route = ctx.original_route
        if isinstance(route, APIRoute) and ctx.path.startswith(C):
            for method in sorted(route.methods):
                found.append((method, ctx.path.removeprefix(API), route))
    return found


def _rule(route: APIRoute) -> tuple[str, Any]:
    def walk(dependant) -> list[tuple[str, Any]]:
        rules = []
        for dep in dependant.dependencies:
            rule = getattr(dep.call, ACCESS_ATTR, None)
            if rule:
                rules.append(rule)
            rules.extend(walk(dep))
        return rules

    rules = walk(route.dependant)
    assert len(rules) == 1, rules
    return rules[0]


# --- AC1: the migration ---------------------------------------------------------------------------


def test_the_migration_creates_the_ten_tables_and_the_two_masters_with_shared_columns(engine):
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    for table in TABLES:
        assert table in tables, table
        cols = {c["name"] for c in insp.get_columns(table)}
        assert {
            "id",
            "organisation_id",
            "version",
            "is_active",
            "created_by",
            "legacy_source",
            "legacy_table",
            "legacy_id",
        } <= cols, table
        assert f"uq_{table}_legacy" in {ix["name"] for ix in insp.get_indexes(table)}, table
        assert ("branch_id" in cols) == (table in BRANCH_TABLES), table
        assert all(fk["options"].get("ondelete") == "RESTRICT" for fk in insp.get_foreign_keys(table)), table


def test_the_migration_creates_the_keys_indexes_and_constraints(engine):
    with engine.connect() as conn:

        def indexdef(name: str) -> str:
            return conn.execute(
                text("SELECT indexdef FROM pg_indexes WHERE indexname = :n"), {"n": name}
            ).scalar_one()

        use = indexdef("uq_checklist_template_use")
        assert "UNIQUE" in use and "(organisation_id, use)" in use and "WHERE is_active" in use
        visit = indexdef("uq_assessment_visit")
        assert "UNIQUE" in visit and "is_active" in visit and "visit_id IS NOT NULL" in visit
        assert "NULLS NOT DISTINCT" in indexdef("uq_assessment_selection_value")
        sequences = set(conn.execute(text("SELECT sequencename FROM pg_sequences")).scalars())
        checks = {
            row[0]: row[1]
            for row in conn.execute(
                text("SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint WHERE contype = 'c'")
            )
        }
    assert {"checklist_question_key_seq", "checklist_option_key_seq"} <= sequences
    for name in (
        "ck_checklist_template_use",
        "ck_checklist_question_kind",
        "ck_checklist_template_version_number_range",
        "ck_assessment_origin",
        "ck_assessment_visit_unless_migration",
        "ck_assessment_carried_from_when_linked",
        "ck_assessment_version_kind",
        "ck_assessment_version_primary_concern_unless_migrated",
        "ck_assessment_selection_kind",
        "ck_assessment_selection_column_of_kind",
    ):
        assert name in checks, name
    assert "consultation" in checks["ck_checklist_template_use"]
    insp = inspect(engine)
    uniques = {tuple(u["column_names"]) for u in insp.get_unique_constraints("checklist_question")}
    assert ("template_version_id", "question_key") in uniques
    uniques = {tuple(u["column_names"]) for u in insp.get_unique_constraints("checklist_template_version")}
    assert ("template_id", "number") in uniques


def test_every_new_column_names_its_source_or_is_marked_added():
    shared = {
        "id",
        "created_at",
        "updated_at",
        "is_active",
        "version",
        "created_by",
        "updated_by",
        "organisation_id",
        "legacy_source",
        "legacy_table",
        "legacy_id",
    }
    from app.models.registry import Base

    empty = [
        f"{t.name}.{c.name}"
        for t in Base.metadata.sorted_tables
        if t.name in TABLES
        for c in t.c
        if c.name not in shared and not c.info.get("source")
    ]
    assert empty == []
    question = Base.metadata.tables["checklist_question"].c
    assert question["text"].info["source"].startswith("Tbl_Questionnaire.")
    assert question["kind"].info["source"].startswith("Tbl_Questionnaire.")


def _alembic():
    from alembic.config import Config

    from alembic import command
    from app.core.db import _normalise

    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.attributes["database_uri"] = _normalise(TEST_URI)
    return command, cfg


def test_the_migration_round_trips(engine):
    command, cfg = _alembic()
    try:
        command.downgrade(cfg, "a3f7c9e1d5b8")
        insp = inspect(engine)
        down_tables = set(insp.get_table_names())
        with engine.connect() as conn:
            down_sequences = set(conn.execute(text("SELECT sequencename FROM pg_sequences")).scalars())
    finally:
        command.upgrade(cfg, "head")
    assert not down_tables & set(TABLES)
    assert {"treatment_journey", "visit", "treatment_category"} <= down_tables
    assert not down_sequences & {"checklist_question_key_seq", "checklist_option_key_seq"}
    assert set(TABLES) <= set(inspect(engine).get_table_names())


# --- AC3: permissions, the retired setting, labels -------------------------------------------------


def test_the_four_codes_are_declared_with_their_role_defaults():
    for code, roles in CODES.items():
        assert code in PERMISSIONS, code
        assert set(DEFAULT_ROLES[code]) == set(roles), code
    assert {c for c in PERMISSIONS if c.startswith(("assessments.", "checklists."))} == set(CODES)
    assert PERMISSIONS["assessments.view"][0] == "assessments"
    assert MODULE_TITLES["assessments"] == "Initial assessment"
    assert PERMISSIONS["checklists.manage"][0] == "checklists"  # codes are namespaced by their module
    assert MODULE_TITLES["checklists"] == "Checklist templates"
    assert {PERMISSIONS[c][0] for c in CODES} <= set(MODULE_TITLES)


def test_every_route_declares_its_one_rule_and_there_is_no_delete_route():
    routes = _routes()
    assert not [p for m, p, _ in routes if m == "DELETE"]
    found = {(m, p): _rule(r) for m, p, r in routes}
    assert found == ROUTES


def test_a_delete_request_is_refused_and_the_template_stays(w):
    made = w.created()
    r = w.client.delete(f"{C}/{made['template']['id']}", headers=w.admin)
    assert r.status_code == 405
    assert w.client.get(f"{C}/{made['template']['id']}", headers=w.admin).status_code == 200


def test_the_manager_reads_read_only_and_the_other_roles_are_refused(w):
    detail = _template(w)
    tid = detail["template"]["id"]
    manager = w.users["manager"]
    assert ok(w.client.get(C, headers=manager))["items"]
    assert ok(w.client.get(f"{C}/{tid}", headers=manager))["template"]["id"] == tid
    assert w.client.get(f"{C}/{tid}/versions/1", headers=manager).status_code == 200
    for role in ("manager", "reception", "doctor", "procedure_staff", "pharmacist"):
        headers = w.users[role]
        error(w.create(headers=headers, use="reception_intake"), 403, "forbidden")
        error(
            w.client.patch(f"{C}/{tid}", json={"name": "Invented", "version": 1}, headers=headers),
            403,
            "forbidden",
        )
        error(
            w.save(tid, detail["current"]["version"], payload(detail["current"]), headers=headers),
            403,
            "forbidden",
        )
        if role != "manager":
            for url in (C, f"{C}/{tid}", f"{C}/{tid}/versions/1"):
                error(w.client.get(url, headers=headers), 403, "forbidden")


def test_a_role_with_only_checklists_manage_reads_and_writes(w):
    gen = Synthetic(w.db, seed=72)
    role = gen.role(w.world.organisation, "inv_builder", ["checklists.manage"])
    user = gen.user(w.world.organisation, "inv.builder", PASSWORD, roles=[role], branches=w.world.branches)
    headers = sign_in(w.client, user.username)
    made = ok(w.create(headers=headers), 201)
    assert ok(w.client.get(f"{C}/{made['template']['id']}", headers=headers))["current"]["number"] == 1


def test_the_later_stage_intake_setting_is_retired():
    from app.modules.settings.catalogue import CATALOGUE

    assert "registration.intake_checklist_version" not in CATALOGUE


def test_the_activity_history_names_the_new_tables():
    from app.modules.audit.activity import TABLE_LABELS

    for table in (
        "checklist_template",
        "checklist_template_version",
        "checklist_question",
        "checklist_option",
        "assessment",
        "assessment_version",
        "assessment_selection",
        "assessment_answer",
        "assessment_answer_option",
    ):
        assert table in TABLE_LABELS, table
    assert TABLE_LABELS["checklist_template"] == "Checklist template"
    assert TABLE_LABELS["assessment"] == "Initial assessment"


# --- Create and rename ----------------------------------------------------------------------------


def test_create_makes_the_template_with_an_empty_version_1(w):
    made = w.created()
    assert made["template"]["name"] == "Invented Intake" and made["template"]["use"] == "reception_intake"
    assert made["current"]["number"] == 1 and made["current"]["questions"] == []
    assert made["current"]["used"] is False and made["current"]["not_ready"] == []
    versions = w.db.scalars(
        select(ChecklistTemplateVersion).where(ChecklistTemplateVersion.template_id == made["template"]["id"])
    ).all()
    assert [v.number for v in versions] == [1]
    assert w.db.get(ChecklistTemplate, made["template"]["id"]).organisation_id == w.org


def test_create_refuses_a_use_not_enabled_a_missing_name_and_a_taken_use(w):
    for use in ("consultation", "invented_use"):
        body = error(w.create(use=use), 422, "checklist_use_not_enabled")
        assert body["field"] == "use"
    assert error(w.create(name="   "), 422, "required")["field"] == "name"
    w.created()
    error(w.create(name="Invented Second Intake"), 409, "checklist_use_taken")


def test_a_repeated_create_with_one_key_makes_one_template(w):
    idem = key()
    first = w.create(idem=idem)
    second = w.create(idem=idem)
    assert first.status_code == second.status_code == 201
    assert first.json() == second.json() and second.headers.get("Idempotent-Replay") == "true"
    count = w.db.scalar(
        select(func.count()).select_from(ChecklistTemplate).where(ChecklistTemplate.organisation_id == w.org)
    )
    assert count == 1


def test_rename_carries_the_version_and_refuses_a_stale_copy(w):
    made = w.created()
    tid, version = made["template"]["id"], made["template"]["version"]
    renamed = ok(
        w.client.patch(
            f"{C}/{tid}", json={"name": "Invented Intake Form", "version": version}, headers=w.admin
        )
    )
    assert renamed["template"]["name"] == "Invented Intake Form"
    assert renamed["template"]["version"] == version + 1
    error(
        w.client.patch(f"{C}/{tid}", json={"name": "Invented Late", "version": version}, headers=w.admin),
        409,
        "stale_record",
    )
    assert (
        error(
            w.client.patch(f"{C}/{tid}", json={"name": "", "version": version + 1}, headers=w.admin),
            422,
            "required",
        )["field"]
        == "name"
    )


def test_the_list_shows_use_current_version_and_questions_needing_options(w):
    detail = _template(w, [*STARTING, {"text": "Invented: which areas?", "kind": "multiple_choice"}])
    items = ok(w.client.get(C, headers=w.admin))["items"]
    item = next(i for i in items if i["id"] == detail["template"]["id"])
    assert item["use"] == "reception_intake" and item["use_label"] == "Reception intake"
    assert item["current_number"] == 1 and item["questions"] == 4 and item["not_ready"] == 1


# --- Saving the current version (AC2, AC3) --------------------------------------------------------


def test_a_save_on_an_unused_version_changes_it_in_place(w):
    made = w.created()
    tid = made["template"]["id"]
    answer = w.saved(tid, made["current"]["version"], STARTING)
    assert answer["created"] is False and answer["number"] == 1
    assert answer["version"] == made["current"]["version"] + 1
    assert answer["not_ready"] == []
    detail = w.detail(tid)
    current = detail["current"]
    assert current["number"] == 1 and current["version"] == answer["version"]
    assert [q["text"] for q in current["questions"]] == [q["text"] for q in STARTING]
    assert [q["sort_order"] for q in current["questions"]] == [1, 2, 3]
    assert [o["label"] for o in current["questions"][0]["options"]] == ["Invented acne", "Invented pigment"]
    assert all(q["question_key"] for q in current["questions"])
    # Edited again in place: the same rows, the same keys.
    rows_before = _rows(w.db, current["id"])
    edited = payload(current)
    edited[1]["text"] = "Invented: any allergies at all?"
    again = w.saved(tid, current["version"], edited)
    assert again["created"] is False and again["number"] == 1
    rows_after = _rows(w.db, current["id"])
    assert [r[0] for r in rows_after] == [r[0] for r in rows_before]
    assert rows_after[1][2] == "Invented: any allergies at all?"
    assert len(w.detail(tid)["versions"]) == 1


def test_a_save_on_a_used_version_creates_the_next_and_leaves_the_used_one_and_its_answers(w):
    detail = _template(w)
    tid, current = detail["template"]["id"], detail["current"]
    used = _use(w, current["id"])
    before = _rows(w.db, current["id"])
    answers_before = [
        (a.id, a.question_id, a.text_value, a.yes_no, a.version)
        for a in w.db.scalars(select(AssessmentAnswer).order_by(AssessmentAnswer.id))
    ]
    assert w.detail(tid)["current"]["used"] is True

    edited = payload(w.detail(tid)["current"])
    edited[0]["text"] = "Invented: what brings you here today?"
    edited[0]["options"][1]["is_active"] = False  # deactivate an option
    edited[2]["is_active"] = False  # deactivate a question
    edited.append({"text": "Invented: previous treatments?", "kind": "free_text"})
    answer = w.saved(tid, current["version"], edited)
    assert answer["created"] is True and answer["number"] == 2

    # The used version and its answers are unchanged (BR-ASM-010).
    assert _rows(w.db, current["id"]) == before
    assert [
        (a.id, a.question_id, a.text_value, a.yes_no, a.version)
        for a in w.db.scalars(select(AssessmentAnswer).order_by(AssessmentAnswer.id))
    ] == answers_before
    assert w.db.get(Assessment, used.id).template_version_id == current["id"]

    after = w.detail(tid)
    new = after["current"]
    assert new["number"] == 2 and new["used"] is False and new["id"] != current["id"]
    assert [q["question_key"] for q in new["questions"][:3]] == [
        q["question_key"] for q in current["questions"]
    ]
    assert new["questions"][0]["text"] == "Invented: what brings you here today?"
    assert [o["option_key"] for o in new["questions"][0]["options"]] == [
        o["option_key"] for o in current["questions"][0]["options"]
    ]
    assert new["questions"][0]["options"][1]["is_active"] is False
    assert new["questions"][2]["is_active"] is False  # deactivated, still listed
    assert new["questions"][3]["question_key"] not in {q["question_key"] for q in current["questions"]}
    assert [(v["number"], v["used"]) for v in after["versions"]] == [(2, False), (1, True)]

    # Version 1 is still read as it was, from its own rows.
    old = ok(w.client.get(f"{C}/{tid}/versions/1", headers=w.admin))["version"]
    assert old["number"] == 1 and old["used"] is True
    assert [q["text"] for q in old["questions"]] == [q["text"] for q in STARTING]
    assert all(q["is_active"] for q in old["questions"])


def test_the_version_history_names_who_created_each_version(w):
    """Tech spec #70: the version history shows number, created by and at, used or not (#75 review F2)."""
    detail = _template(w)
    tid, current = detail["template"]["id"], detail["current"]
    _use(w, current["id"])
    edited = payload(current)
    edited[0]["text"] = "Invented: what brings you here now?"
    w.saved(tid, current["version"], edited)  # used: version 2
    admin = w.world.users["admin"]
    history = w.detail(tid)["versions"]
    assert [v["number"] for v in history] == [2, 1]
    for row in history:
        assert row["created_by"] == admin.id
        assert row["created_by_name"] == admin.full_name
        assert row["created_at"]


def test_a_deactivated_question_and_option_still_list_on_the_version_that_holds_them(w):
    detail = _template(w)
    tid, current = detail["template"]["id"], detail["current"]
    edited = payload(current)
    edited[0]["options"][0]["is_active"] = False
    edited[1]["is_active"] = False
    w.saved(tid, current["version"], edited)  # unused: in place
    _use(w, current["id"])
    shown = ok(w.client.get(f"{C}/{tid}/versions/1", headers=w.admin))["version"]
    assert shown["questions"][1]["is_active"] is False
    assert shown["questions"][0]["options"][0]["is_active"] is False
    # And they are copied, still deactivated, into the next version.
    nxt = payload(w.detail(tid)["current"])
    nxt[2]["text"] = "Invented: taking any medicines?"
    w.saved(tid, w.detail(tid)["current"]["version"], nxt)
    copy = w.detail(tid)["current"]
    assert copy["number"] == 2
    assert copy["questions"][1]["is_active"] is False
    assert copy["questions"][0]["options"][0]["is_active"] is False


def test_after_a_used_version_a_burst_of_edits_makes_one_new_version(w):
    detail = _template(w)
    tid, current = detail["template"]["id"], detail["current"]
    _use(w, current["id"])
    edited = payload(current)
    edited[1]["text"] = "Invented: allergies (first edit)"
    first = w.saved(tid, current["version"], edited)
    assert first["created"] is True and first["number"] == 2
    second_payload = payload(w.detail(tid)["current"])
    second_payload[1]["text"] = "Invented: allergies (second edit)"
    second = w.saved(tid, first["version"], second_payload)
    assert second["created"] is False and second["number"] == 2
    assert [v["number"] for v in w.detail(tid)["versions"]] == [2, 1]


def test_a_save_with_nothing_changed_makes_no_version(w):
    detail = _template(w)
    tid, current = detail["template"]["id"], detail["current"]
    _use(w, current["id"])
    answer = w.saved(tid, current["version"], payload(current))
    assert answer["created"] is False and answer["number"] == 1 and answer["version"] == current["version"]
    assert len(w.detail(tid)["versions"]) == 1


def test_a_stale_copy_of_a_used_version_is_refused_against_the_next_version_after_its_in_place_edit(w):
    """Review #71 F1: the counter of a copy of version n never matches version n+1."""
    detail = _template(w)
    tid, v1 = detail["template"]["id"], detail["current"]
    _use(w, v1["id"])
    stale = payload(v1)  # user B loaded version 1
    first = payload(v1)
    first[1]["text"] = "Invented: allergies (A, first)"
    created = w.saved(tid, v1["version"], first)  # user A: version 2
    assert created["created"] is True and created["number"] == 2
    second = payload(w.detail(tid)["current"])
    second[1]["text"] = "Invented: allergies (A, second)"
    w.saved(tid, created["version"], second)  # A edits version 2 in place
    stale[1]["text"] = "Invented: allergies (B, stale)"
    error(w.save(tid, v1["version"], stale), 409, "stale_record")
    current = w.detail(tid)
    assert current["current"]["number"] == 2 and len(current["versions"]) == 2
    assert current["current"]["questions"][1]["text"] == "Invented: allergies (A, second)"


def test_a_stale_counter_answers_409_and_changes_nothing(w):
    detail = _template(w)
    tid, current = detail["template"]["id"], detail["current"]
    edited = payload(current)
    edited[1]["text"] = "Invented: allergies?"
    w.saved(tid, current["version"], edited)
    late = payload(current)
    late[1]["text"] = "Invented: late edit"
    error(w.save(tid, current["version"], late), 409, "stale_record")
    assert w.detail(tid)["current"]["questions"][1]["text"] == "Invented: allergies?"
    assert error(w.save(tid, None, late), 422, "version_required")["field"] == "version"  # type: ignore[arg-type]


def test_a_repeated_save_with_one_key_makes_one_version(w):
    detail = _template(w)
    tid, current = detail["template"]["id"], detail["current"]
    _use(w, current["id"])
    edited = payload(current)
    edited.append({"text": "Invented: anything else?", "kind": "free_text"})
    idem = key()
    first = w.save(tid, current["version"], edited, idem=idem)
    second = w.save(tid, current["version"], edited, idem=idem)
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json() and second.headers.get("Idempotent-Replay") == "true"
    assert [v["number"] for v in w.detail(tid)["versions"]] == [2, 1]
    error(w.save(tid, current["version"], payload(current), idem=idem), 409, "idempotency_key_reused")
    error(
        w.client.put(f"{C}/{tid}/versions/current", json={"version": 1, "questions": []}, headers=w.admin),
        400,
        "idempotency_key_required",
    )


def test_the_save_refusals_name_their_field(w):
    detail = _template(w)
    tid, current = detail["template"]["id"], detail["current"]
    body = error(w.save(tid, current["version"], payload(current)[:2]), 422, "question_missing")
    assert body["field"] == "questions"
    dropped = payload(current)
    dropped[0]["options"] = dropped[0]["options"][:1]
    assert (
        error(w.save(tid, current["version"], dropped), 422, "option_missing")["field"]
        == "questions[0].options"
    )
    bad = payload(current)
    bad[1]["options"] = [{"label": "Invented not allowed"}]
    assert (
        error(w.save(tid, current["version"], bad), 422, "options_not_allowed")["field"]
        == "questions[1].options"
    )
    many = [{"text": f"Invented q{i}", "kind": "free_text"} for i in range(201)]
    assert (
        error(w.save(tid, current["version"], payload(current) + many), 422, "too_many")["field"]
        == "questions"
    )
    control = payload(current)
    control[1]["text"] = "Invented\x07bell"
    r = w.save(tid, current["version"], control)
    assert r.status_code == 422 and "\x07" not in r.text and "bell" not in r.text


def test_a_version_without_options_on_a_choice_question_is_saved_and_listed_not_ready(w):
    made = w.created()
    tid = made["template"]["id"]
    answer = w.saved(
        tid,
        made["current"]["version"],
        [*STARTING, {"text": "Invented: which areas?", "kind": "multiple_choice"}],
    )
    current = w.detail(tid)["current"]
    assert answer["not_ready"] == [current["questions"][3]["question_key"]]
    assert current["not_ready"] == answer["not_ready"]


def test_current_version_is_the_highest_number_of_the_active_template_of_the_use(w, db):
    from app.modules.checklists import service

    assert service.current_version(db, w.org, "reception_intake") is None
    detail = _template(w)
    tid, current = detail["template"]["id"], detail["current"]
    assert service.current_version(db, w.org, "reception_intake").id == current["id"]
    assert service.is_used(db, current["id"]) is False
    _use(w, current["id"])
    assert service.is_used(db, current["id"]) is True
    edited = payload(current)
    edited[1]["text"] = "Invented: allergies now?"
    w.saved(tid, current["version"], edited)
    assert service.current_version(db, w.org, "reception_intake").number == 2


# --- Isolation (AC3) ------------------------------------------------------------------------------


def test_another_organisations_template_answers_404(w, other_world):
    detail = _template(w)
    tid, current = detail["template"]["id"], detail["current"]
    foreign = sign_in(w.client, other_world.users["admin"].username)
    assert all(i["id"] != tid for i in ok(w.client.get(C, headers=foreign))["items"])
    for url in (f"{C}/{tid}", f"{C}/{tid}/versions/1"):
        error(w.client.get(url, headers=foreign), 404, "not_found")
    error(
        w.client.patch(f"{C}/{tid}", json={"name": "Invented", "version": 1}, headers=foreign),
        404,
        "not_found",
    )
    error(w.save(tid, current["version"], payload(current), headers=foreign), 404, "not_found")
    # The other organisation has its own template of the same use.
    assert ok(w.create(headers=foreign), 201)["template"]["id"] != tid
    error(w.client.get(f"{C}/{tid}/versions/9", headers=w.admin), 404, "not_found")


# --- Audit and masking (inv#6, inv#21) -----------------------------------------------------------


def test_template_writes_are_audited(w):
    detail = _template(w)
    tables = set(w.db.scalars(select(AuditLog.table_name).where(AuditLog.organisation_id == w.org)))
    assert {
        "checklist_template",
        "checklist_template_version",
        "checklist_question",
        "checklist_option",
    } <= tables
    q = detail["current"]["questions"][0]
    rows = w.db.scalars(
        select(AuditLog).where(
            AuditLog.table_name == "checklist_question", AuditLog.record_id == str(q["id"])
        )
    ).all()
    assert [r.action for r in rows] == ["insert"]


def test_free_text_answers_and_observations_are_masked_in_the_audit_row(w):
    detail = _template(w)
    _use(w, detail["current"]["id"])
    rows = w.db.scalars(
        select(AuditLog).where(AuditLog.table_name.in_(("assessment_answer", "assessment_version")))
    ).all()
    assert rows
    for row in rows:
        dumped = repr(row.before) + repr(row.after)
        assert SECRET_ANSWER not in dumped and SECRET_OBSERVATION not in dumped
    assert any((r.after or {}).get("text_value") == MASK for r in rows)
    assert any((r.after or {}).get("observations") == MASK for r in rows)


# --- AC2: a fill holding the version races a save (two real sessions) -----------------------------


@dataclass
class Committed:
    actor: Actor
    template_id: int
    version_id: int
    counter: int
    question_key: int
    patient_id: int
    visit_id: int
    branch_id: int


@contextmanager
def _committed(engine) -> Iterator[Committed]:
    """An invented organisation, clinic branch, doctor, patient with a visit, and a reception-intake
    template whose version 1 holds one free-text question, committed; everything removed afterwards."""
    with own_session(engine) as setup:
        org_id: int | None = None
        try:
            code = "CK" + uuid.uuid4().hex[:6].upper()
            org = Organisation(code=code, name="Invented Checklist Race Clinic")
            setup.add(org)
            setup.flush()
            org_id = org.id
            branch = Branch(
                organisation_id=org.id, code=code + "1", name="Invented Race Branch", kind="clinic"
            )
            setup.add(branch)
            setup.flush()
            doc = Doctor(organisation_id=org.id, name="Dr Invented Checkrace")
            person = Patient(
                organisation_id=org.id,
                branch_id=branch.id,
                patient_number=f"{code}P",
                full_name="Invented Checkrace Person",
                mobile="+919000071301",
            )
            template = ChecklistTemplate(
                organisation_id=org.id, name="Invented Intake", use="reception_intake"
            )
            setup.add_all([doc, person, template])
            setup.flush()
            visit = Visit(
                organisation_id=org.id,
                branch_id=branch.id,
                patient_id=person.id,
                visit_number="OP-R1",
                visited_at=datetime.now(UTC),
                doctor_id=doc.id,
            )
            version = ChecklistTemplateVersion(organisation_id=org.id, template_id=template.id, number=1)
            setup.add_all([visit, version])
            setup.flush()
            question = ChecklistQuestion(
                organisation_id=org.id,
                template_version_id=version.id,
                text="Invented: any allergies?",
                kind="free_text",
                sort_order=1,
            )
            setup.add(question)
            setup.flush()
            actor = Actor(
                user_id=None,
                organisation_id=org.id,
                branch_ids=frozenset({branch.id}),
                all_branches=False,
                active_branch_id=branch.id,
                permissions=frozenset(PERMISSIONS),
            )
            made = Committed(
                actor,
                template.id,
                version.id,
                version.version,
                question.question_key,
                person.id,
                visit.id,
                branch.id,
            )
            setup.commit()
            yield made
        finally:
            setup.rollback()
            if org_id is not None:
                for model in (
                    AssessmentAnswerOption,
                    AssessmentAnswer,
                    AssessmentSelection,
                    AssessmentVersion,
                    Assessment,
                    ChecklistOption,
                    ChecklistQuestion,
                    ChecklistTemplateVersion,
                    ChecklistTemplate,
                    Visit,
                    Patient,
                    Doctor,
                    Concern,
                    AreaOfConcern,
                    Branch,
                ):
                    setup.execute(delete(model).where(model.organisation_id == org_id))
                setup.execute(delete(Organisation).where(Organisation.id == org_id))
            setup.commit()


def _fill(c: Committed):
    """What a fill does to the template version (T2 builds it): hold the version ``FOR SHARE`` and add
    an assessment against it, then keep the transaction open."""

    def action(s: Session) -> None:
        s.execute(
            select(ChecklistTemplateVersion)
            .where(ChecklistTemplateVersion.id == c.version_id)
            .with_for_update(read=True)
        )
        s.add(
            Assessment(
                organisation_id=c.actor.organisation_id,
                branch_id=c.branch_id,
                patient_id=c.patient_id,
                visit_id=c.visit_id,
                template_version_id=c.version_id,
                origin="new",
            )
        )
        s.flush()

    return action


def _save(c: Committed, text: str = "Invented: allergies, reworded"):
    from app.modules.checklists import service
    from app.modules.checklists.schemas import SaveIn

    body = SaveIn.model_validate(
        {
            "version": c.counter,
            "questions": [{"question_key": c.question_key, "text": text, "kind": "free_text"}],
        }
    )
    return lambda s: service.save_current(s, c.actor, c.template_id, body)


def test_a_fill_holding_the_version_makes_a_racing_save_create_the_next_version(engine):
    with _committed(engine) as c:
        first, second, waited, answer = race(engine, c, _fill(c), _save(c))
        assert first == "ok"
        assert waited, "the save did not wait for the fill's shared lock on the version"
        assert second == "ok"
        assert answer["created"] is True and answer["number"] == 2
        with own_session(engine) as check:
            texts = {
                v.number: [
                    q.text
                    for q in check.scalars(
                        select(ChecklistQuestion).where(ChecklistQuestion.template_version_id == v.id)
                    )
                ]
                for v in check.scalars(
                    select(ChecklistTemplateVersion).where(
                        ChecklistTemplateVersion.template_id == c.template_id
                    )
                )
            }
        assert texts == {1: ["Invented: any allergies?"], 2: ["Invented: allergies, reworded"]}


def _used(engine, c: Committed) -> None:
    """Commit an assessment against version 1, so it is used."""
    with own_session(engine) as s:
        s.add(
            Assessment(
                organisation_id=c.actor.organisation_id,
                branch_id=c.branch_id,
                patient_id=c.patient_id,
                visit_id=c.visit_id,
                template_version_id=c.version_id,
                origin="new",
            )
        )
        s.commit()


def test_two_simultaneous_saves_on_a_used_version_give_one_new_version_and_one_stale_record(engine):
    """Review #71 F2: the second save waits, then finds its copy outdated (never a second version 2)."""
    with _committed(engine) as c:
        _used(engine, c)
        first, second, waited, _ = race(
            engine, c, _save(c, "Invented: allergies (first)"), _save(c, "Invented: allergies (second)")
        )
        assert first == "ok"
        assert waited, "the second save did not wait for the first"
        assert second == "stale_record"
        with own_session(engine) as check:
            numbers = list(
                check.scalars(
                    select(ChecklistTemplateVersion.number)
                    .where(ChecklistTemplateVersion.template_id == c.template_id)
                    .order_by(ChecklistTemplateVersion.number)
                )
            )
            texts = list(
                check.scalars(
                    select(ChecklistQuestion.text)
                    .join(
                        ChecklistTemplateVersion,
                        ChecklistTemplateVersion.id == ChecklistQuestion.template_version_id,
                    )
                    .where(
                        ChecklistTemplateVersion.template_id == c.template_id,
                        ChecklistTemplateVersion.number == 2,
                    )
                )
            )
        assert numbers == [1, 2]
        assert texts == ["Invented: allergies (first)"]
