"""Assessments on a visit: fill, Update, No change and a doctor's update (F-07-T2; task #72; PRD #70 req.
4 to 8, 12, 13; REQ-ASM-001, 002, 004, 005, 006, 008; BR-ASM-009, BR-ASM-010; VR-012 to VR-016; D-05;
tech spec #70 §Architecture, §Contracts, §Testing T2).

AC1 (AC-ASM-01) No change copies the last answers onto today's visit, linked, same template version, new
who and when; refused for a non-latest source and with a deactivated value. AC2 (AC-ASM-03) a doctor's
update makes version 2, both readable with who and when; reception 403. AC3 (AC of CAP-03) an assessment
keeps its own template version after the template changed. AC4 two simultaneous fills and two
simultaneous updates (two real sessions), one record per ``Idempotency-Key`` and every fill check. AC5
free text masked in the audit row and absent from error bodies and the log. Every name, question,
option and answer is invented (inv#8).
"""

import logging
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.permissions import ACCESS_ATTR, PERMISSIONS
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
from app.modules.masters.models.treatments import TreatmentCategory
from app.modules.org.models import Branch, Organisation
from app.modules.patients.models import Patient, Visit
from tests.appointments_support import close_patient, doctor, error, ok, outside_branch, patient
from tests.conftest import PASSWORD, sign_in
from tests.journeys_support import own_session, race

API = "/api/v1"
A = f"{API}/assessments"
C = f"{API}/checklists"
BRANCH_HEADER = "x-branch-id"
SECRET_ANSWER = "Invented answer Mirravel 6620"  # must never reach a log, an error or the audit row
SECRET_OBSERVATION = "Invented observation Tolquine 2287"

WRITE_ROUTES = {
    ("POST", "/assessments"): "assessments.fill",
    ("POST", "/assessments/carry-forward"): "assessments.fill",
    ("POST", "/assessments/{assessment_id}/versions"): "assessments.update",
}


def key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


QUESTIONS = [
    {
        "text": "Invented: skin type",
        "kind": "single_choice",
        "required": True,
        "options": [
            {"label": "Invented Dry"},
            {"label": "Invented Oily"},
            {"label": "Invented Retired", "is_active": False},
        ],
    },
    {
        "text": "Invented: conditions in the past",
        "kind": "multiple_choice",
        "options": [{"label": "Invented Eczema"}, {"label": "Invented Asthma"}],
    },
    {"text": "Invented: known allergies", "kind": "free_text"},
    {"text": "Invented: taking any medicines", "kind": "yes_no", "required": True},
    {"text": "Invented: an old question", "kind": "free_text", "required": True, "is_active": False},
]


@dataclass
class World:
    client: TestClient
    db: Session
    world: SyntheticWorld
    admin: dict[str, str]
    users: dict[str, dict[str, str]]
    user_ids: dict[str, int]
    a1: Branch
    a2: Branch
    doc: Doctor
    template_id: int
    concern: Concern
    concern2: Concern
    concern_off: Concern
    area: AreaOfConcern
    area_off: AreaOfConcern
    cat: TreatmentCategory
    cat_off: TreatmentCategory
    p1: Patient
    p2: Patient
    seq: int = 0

    @property
    def org(self) -> int:
        return self.world.organisation.id

    def current(self) -> dict[str, Any]:
        return ok(self.client.get(f"{C}/{self.template_id}", headers=self.admin))["current"]

    def q(self, kind: str, current: dict[str, Any] | None = None) -> dict[str, Any]:
        return next(
            q for q in (current or self.current())["questions"] if q["kind"] == kind and q["is_active"]
        )

    def visit(self, who: Patient, *, branch: Branch | None = None, days_ago: int = 0) -> Visit:
        self.seq += 1
        row = Visit(
            organisation_id=self.org,
            branch_id=(branch or self.a1).id,
            patient_id=who.id,
            visit_number=f"OP-AS-{self.seq}",
            visited_at=datetime.now(UTC) - timedelta(days=days_ago),
            doctor_id=self.doc.id,
        )
        self.db.add(row)
        self.db.flush()
        return row

    def body(self, visit: Visit, current: dict[str, Any] | None = None, **over: Any) -> dict[str, Any]:
        cur = current or self.current()
        single, multi = self.q("single_choice", cur), self.q("multiple_choice", cur)
        values: dict[str, Any] = {
            "visit_id": visit.id,
            "template_version_id": cur["id"],
            "template_version": cur["version"],
            "primary_concern_id": self.concern.id,
            "secondary_concern_ids": [self.concern2.id],
            "treatment_interest_ids": [self.cat.id],
            "area_ids": [self.area.id],
            "observations": SECRET_OBSERVATION,
            "answers": [
                {"question_id": single["id"], "option_ids": [single["options"][0]["id"]]},
                {"question_id": multi["id"], "option_ids": [o["id"] for o in multi["options"]]},
                {"question_id": self.q("free_text", cur)["id"], "text_value": SECRET_ANSWER},
                {"question_id": self.q("yes_no", cur)["id"], "yes_no": True},
            ],
        }
        values.update(over)
        return values

    def fill(
        self,
        visit: Visit,
        headers: dict[str, str] | None = None,
        idem: dict[str, str] | None = None,
        **over: Any,
    ):
        return self.client.post(
            A,
            json=self.body(visit, **over),
            headers={**(headers or self.users["reception"]), **(idem or key())},
        )

    def filled(self, visit: Visit, headers: dict[str, str] | None = None, **over: Any) -> dict[str, Any]:
        return ok(self.fill(visit, headers, **over), 201)["assessment"]

    def carry(self, visit: Visit, source: int, headers: dict[str, str] | None = None):
        return self.client.post(
            f"{A}/carry-forward",
            json={"visit_id": visit.id, "from_assessment_id": source},
            headers={**(headers or self.users["reception"]), **key()},
        )

    def update(
        self,
        assessment: dict[str, Any],
        headers: dict[str, str] | None = None,
        current: dict[str, Any] | None = None,
        **over: Any,
    ):
        values = {
            k: v
            for k, v in self.body(Visit(id=0), current).items()
            if k not in ("visit_id", "template_version_id", "template_version")
        }
        values["version"] = assessment["version"]
        values.update(over)
        return self.client.post(
            f"{A}/{assessment['id']}/versions",
            json=values,
            headers={**(headers or self.users["doctor"]), **key()},
        )

    def save_template(self, questions: list[dict[str, Any]]) -> dict[str, Any]:
        cur = self.current()
        return ok(
            self.client.put(
                f"{C}/{self.template_id}/versions/current",
                json={"version": cur["version"], "questions": questions},
                headers={**self.admin, **key()},
            )
        )

    def versions(self, assessment_id: int) -> list[AssessmentVersion]:
        self.db.expire_all()
        return list(
            self.db.scalars(
                select(AssessmentVersion)
                .where(AssessmentVersion.assessment_id == assessment_id)
                .order_by(AssessmentVersion.number)
            )
        )


def payload(current: dict[str, Any]) -> list[dict[str, Any]]:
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
        for q in current["questions"]
    ]


@pytest.fixture
def w(client, db, world) -> World:
    a1, a2 = world.branches
    org = world.organisation.id
    admin = sign_in(client, world.users["admin"].username)
    made = client.post(
        C, json={"name": "Invented Intake", "use": "reception_intake"}, headers={**admin, **key()}
    )
    created = ok(made, 201)
    ok(
        client.put(
            f"{C}/{created['template']['id']}/versions/current",
            json={"version": created["current"]["version"], "questions": QUESTIONS},
            headers={**admin, **key()},
        )
    )

    def master(model: Any, name: str, active: bool = True) -> Any:
        row = model(organisation_id=org, name=name, is_active=active)
        db.add(row)
        db.flush()
        return row

    gen = Synthetic(db, seed=72)
    users: dict[str, dict[str, str]] = {}
    user_ids: dict[str, int] = {}
    for role in ("reception", "doctor", "manager", "procedure_staff"):
        user = gen.user(
            world.organisation, f"inv.asm.{role}", PASSWORD, roles=[world.roles[role]], branches=[a1, a2]
        )
        sign_in_limiter.reset()
        users[role] = sign_in(client, user.username)
        user_ids[role] = user.id
    return World(
        client=client,
        db=db,
        world=world,
        admin=admin,
        users=users,
        user_ids=user_ids,
        a1=a1,
        a2=a2,
        doc=doctor(db, a1, "Dr Invented Assessa"),
        template_id=created["template"]["id"],
        concern=master(Concern, "Invented Breakouts"),
        concern2=master(Concern, "Invented Dullness"),
        concern_off=master(Concern, "Invented Retired Concern", False),
        area=master(AreaOfConcern, "Invented Cheeks"),
        area_off=master(AreaOfConcern, "Invented Old Area", False),
        cat=master(TreatmentCategory, "Invented Peels"),
        cat_off=master(TreatmentCategory, "Invented Old Care", False),
        p1=patient(db, a1, "ZAS0001", "Invented Pellora Quine", "+919000072101"),
        p2=patient(db, a1, "ZAS0002", "Invented Second Quine", "+919000072102"),
    )


def _routes() -> list[tuple[str, str, APIRoute]]:
    found = []
    for ctx in iter_route_contexts(create_app().routes):
        route = ctx.original_route
        if isinstance(route, APIRoute) and ctx.path.startswith(A):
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


# --- Routes and rights ----------------------------------------------------------------------------


def test_each_write_route_declares_its_permission_and_there_is_no_delete_route():
    found = {(m, p): _rule(r) for m, p, r in _routes() if m != "GET"}
    for route, permission in WRITE_ROUTES.items():
        assert found.get(route) == ("permission", permission), route
    assert not [r for r in found if r[0] == "DELETE"]


def test_a_user_without_fill_is_refused(w):
    visit = w.visit(w.p1)
    error(w.fill(visit, w.users["manager"]), 403, "forbidden")
    error(w.carry(visit, 1, w.users["procedure_staff"]), 403, "forbidden")


# --- Fill ------------------------------------------------------------------------------------------


def test_reception_fills_an_assessment_on_todays_visit(w):
    visit = w.visit(w.p1)
    made = w.filled(visit)
    assert made["origin"] == "new" and made["carried_from_id"] is None
    assert made["visit_id"] == visit.id and made["patient_id"] == w.p1.id and made["branch_id"] == w.a1.id
    assert made["template_version_id"] == w.current()["id"]
    assert made["number"] == 1 and made["kind"] == "filled"
    assert made["filled_by"] == w.user_ids["reception"] and made["filled_at"]
    assert SECRET_ANSWER not in str(made) and SECRET_OBSERVATION not in str(made)
    [snapshot] = w.versions(made["id"])
    assert (snapshot.primary_concern_id, snapshot.observations) == (w.concern.id, SECRET_OBSERVATION)
    assert snapshot.filled_by == w.user_ids["reception"]
    selections = {
        (s.kind, s.concern_id or s.treatment_category_id or s.area_id)
        for s in w.db.scalars(
            select(AssessmentSelection).where(AssessmentSelection.assessment_version_id == snapshot.id)
        )
    }
    assert selections == {
        ("secondary_concern", w.concern2.id),
        ("treatment_interest", w.cat.id),
        ("area", w.area.id),
    }
    answers = w.db.scalars(
        select(AssessmentAnswer).where(AssessmentAnswer.assessment_version_id == snapshot.id)
    ).all()
    assert len(answers) == 4
    assert {a.text_value for a in answers} == {None, SECRET_ANSWER}
    chosen = w.db.scalar(
        select(func.count())
        .select_from(AssessmentAnswerOption)
        .where(AssessmentAnswerOption.answer_id.in_([a.id for a in answers]))
    )
    assert chosen == 3


def test_a_doctor_may_fill_too(w):
    assert w.filled(w.visit(w.p1), w.users["doctor"])["filled_by"] == w.user_ids["doctor"]


def test_the_primary_reason_is_required(w):
    body = error(w.fill(w.visit(w.p1), primary_concern_id=None), 422, "required")
    assert body["field"] == "primary_concern_id"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("primary_concern_id", "concern_off"),
        ("secondary_concern_ids", "concern_off"),
        ("treatment_interest_ids", "cat_off"),
        ("area_ids", "area_off"),
        ("secondary_concern_ids", "area"),  # an area is not a concern
    ],
)
def test_an_inactive_or_wrong_master_value_is_refused(w, field, value):
    row_id = getattr(w, value).id
    over = {field: row_id if field == "primary_concern_id" else [row_id]}
    body = error(w.fill(w.visit(w.p1), **over), 422, "invalid_value")
    assert body["field"] == field


def test_a_concern_of_another_organisation_is_refused(w, other_world):
    foreign = Concern(organisation_id=other_world.organisation.id, name="Invented Foreign Concern")
    w.db.add(foreign)
    w.db.flush()
    error(w.fill(w.visit(w.p1), primary_concern_id=foreign.id), 422, "invalid_value")


def test_an_inactive_option_is_refused(w):
    single = w.q("single_choice")
    retired = next(o for o in single["options"] if not o["is_active"])
    answers = w.body(w.visit(w.p1))["answers"]
    answers[0]["option_ids"] = [retired["id"]]
    body = error(w.fill(w.visit(w.p1), answers=answers), 422, "invalid_value")
    assert body["field"] == "answers[0].option_ids"


def test_a_required_question_must_be_answered(w):
    visit = w.visit(w.p1)
    answers = w.body(visit)["answers"][:3]  # no yes/no answer
    body = error(w.fill(visit, answers=answers), 422, "required")
    assert body["details"] == {"question_id": w.q("yes_no")["id"]}


def test_a_closed_or_inactive_patient_is_refused(w):
    visit = w.visit(w.p1)
    close_patient(w.db, w.p1, w.p2, w.world.users["admin"].id)
    error(w.fill(visit), 409, "patient_closed")
    visit2 = w.visit(w.p2)
    w.p2.is_active = False
    w.db.flush()
    error(w.fill(visit2), 409, "patient_inactive")


def test_an_outside_location_is_refused(w):
    camp = outside_branch(w.db, w.world)
    error(w.fill(w.visit(w.p1), {**w.admin, BRANCH_HEADER: str(camp.id)}), 409, "outside_location")


def test_a_visit_not_today_or_at_another_branch_is_refused(w):
    error(w.fill(w.visit(w.p1, days_ago=1)), 409, "visit_not_today")
    error(w.fill(w.visit(w.p1, branch=w.a2)), 409, "visit_not_today")


def test_a_visit_at_a_branch_the_user_does_not_hold_is_not_found(w):
    lone = Synthetic(w.db, seed=73).user(
        w.world.organisation, "inv.asm.lone", PASSWORD, roles=[w.world.roles["reception"]], branches=[w.a2]
    )
    sign_in_limiter.reset()
    error(w.fill(w.visit(w.p1), sign_in(w.client, lone.username)), 404, "not_found")


def test_a_visit_holds_one_assessment(w):
    visit = w.visit(w.p1)
    first = w.filled(visit)
    body = error(w.fill(visit, w.users["doctor"]), 409, "assessment_exists")
    assert body["details"] == {"assessment_id": first["id"]}


def test_a_repeated_fill_with_one_key_makes_one_record(w):
    visit = w.visit(w.p1)
    idem = key()
    first = w.fill(visit, idem=idem)
    again = w.fill(visit, idem=idem)
    assert first.status_code == again.status_code == 201
    assert again.headers.get("Idempotent-Replay") == "true"
    assert first.json() == again.json()
    count = w.db.scalar(select(func.count()).select_from(Assessment).where(Assessment.visit_id == visit.id))
    assert count == 1


def test_a_template_changed_in_place_while_the_form_was_open_is_refused(w):
    loaded = w.current()
    w.save_template(
        [{**q, "text": q["text"] + " (reworded)"} if i == 2 else q for i, q in enumerate(payload(loaded))]
    )
    assert w.current()["id"] == loaded["id"]  # unused: changed in place
    error(w.fill(w.visit(w.p1), current=loaded), 409, "checklist_changed")


def test_a_form_of_a_version_that_is_no_longer_current_is_refused(w):
    loaded = w.current()
    w.filled(w.visit(w.p1))  # version 1 is used now
    w.save_template(
        [{**q, "text": q["text"] + " (v2)"} if i == 2 else q for i, q in enumerate(payload(loaded))]
    )
    assert w.current()["id"] != loaded["id"]
    error(w.fill(w.visit(w.p2), current=loaded), 409, "checklist_changed")


def test_a_version_with_a_choice_question_without_options_cannot_be_filled(w):
    loaded = w.current()
    w.save_template([*payload(loaded), {"text": "Invented: new choice", "kind": "multiple_choice"}])
    error(w.fill(w.visit(w.p1)), 409, "checklist_not_ready")


def test_a_question_of_another_template_version_is_refused(w):
    old = w.current()
    w.filled(w.visit(w.p1))
    w.save_template([*payload(old), {"text": "Invented: sun exposure", "kind": "free_text"}])
    new = w.current()
    visit = w.visit(w.p2)
    answers = w.body(visit, new)["answers"]
    answers[2]["question_id"] = w.q("free_text", old)["id"]  # version 1's question
    body = error(w.fill(visit, current=new, answers=answers), 422, "invalid_value")
    assert body["field"] == "answers[2].question_id"


# --- Update: a new assessment pre-filled from the last one (carried_from_id) ------------------------


def test_update_saves_a_new_assessment_against_the_current_version_linked_to_the_last(w):
    first = w.filled(w.visit(w.p1))
    w.save_template([*payload(w.current()), {"text": "Invented: sun exposure", "kind": "free_text"}])
    current = w.current()
    made = w.filled(w.visit(w.p1), current=current, carried_from_id=first["id"])
    assert made["origin"] == "update" and made["carried_from_id"] == first["id"]
    assert made["template_version_id"] == current["id"] != first["template_version_id"]


def test_update_from_another_patients_assessment_is_refused(w):
    other = w.filled(w.visit(w.p2))
    body = error(w.fill(w.visit(w.p1), carried_from_id=other["id"]), 422, "invalid_value")
    assert body["field"] == "carried_from_id"


# --- AC1: No change (carry forward) ---------------------------------------------------------------


def test_no_change_copies_the_last_answers_onto_todays_visit(w):
    first = w.filled(w.visit(w.p1))
    later = w.visit(w.p1)
    made = ok(w.carry(later, first["id"], w.users["doctor"]), 201)["assessment"]
    assert made["origin"] == "carry_forward" and made["carried_from_id"] == first["id"]
    assert made["visit_id"] == later.id and made["template_version_id"] == first["template_version_id"]
    assert made["kind"] == "carried_forward" and made["number"] == 1
    assert made["filled_by"] == w.user_ids["doctor"] != first["filled_by"]
    [old] = w.versions(first["id"])
    [new] = w.versions(made["id"])
    assert new.filled_at >= old.filled_at
    assert (new.primary_concern_id, new.observations) == (old.primary_concern_id, old.observations)

    def content(version_id: int) -> tuple[set[Any], set[Any]]:
        selections = {
            (s.kind, s.concern_id, s.treatment_category_id, s.area_id)
            for s in w.db.scalars(
                select(AssessmentSelection).where(AssessmentSelection.assessment_version_id == version_id)
            )
        }
        answers = set()
        for a in w.db.scalars(
            select(AssessmentAnswer).where(AssessmentAnswer.assessment_version_id == version_id)
        ):
            options = frozenset(
                w.db.scalars(
                    select(AssessmentAnswerOption.option_id).where(AssessmentAnswerOption.answer_id == a.id)
                )
            )
            answers.add((a.question_id, a.text_value, a.yes_no, options))
        return selections, answers

    assert content(new.id) == content(old.id)
    assert content(new.id)[1]


def test_no_change_needs_the_latest_assessment(w):
    first = w.filled(w.visit(w.p1))
    ok(w.carry(w.visit(w.p1), first["id"]), 201)
    error(w.carry(w.visit(w.p1), first["id"]), 409, "not_latest_assessment")


def test_no_change_with_a_value_deactivated_since_is_refused(w):
    first = w.filled(w.visit(w.p1))
    w.concern2.is_active = False
    w.area.is_active = False
    w.db.flush()
    body = error(w.carry(w.visit(w.p1), first["id"]), 409, "carry_forward_inactive_values")
    assert body["details"] == {"fields": ["secondary_concern_ids", "area_ids"]}


def test_no_change_from_a_migrated_assessment_is_refused_and_writes_nothing(w):
    """A past assessment loaded by the migration (F-22) may have no primary reason and answers that do
    not fit the template; No change refuses it cleanly so reception uses Update (#72 review F1)."""
    cur = w.current()
    migrated = Assessment(
        organisation_id=w.org,
        branch_id=w.a1.id,
        patient_id=w.p1.id,
        visit_id=None,
        template_version_id=cur["id"],
        origin="migration",
        legacy_source="invented",
    )
    w.db.add(migrated)
    w.db.flush()
    version = AssessmentVersion(
        organisation_id=w.org,
        branch_id=w.a1.id,
        assessment_id=migrated.id,
        number=1,
        kind="migrated",
        primary_concern_id=None,
        filled_at=datetime.now(UTC),
    )
    w.db.add(version)
    w.db.flush()
    w.db.add(
        AssessmentAnswer(
            organisation_id=w.org,
            branch_id=w.a1.id,
            assessment_version_id=version.id,
            question_id=w.q("single_choice", cur)["id"],
            text_value="Invented legacy text",
        )
    )
    w.db.flush()
    before = (
        w.db.scalar(select(func.count()).select_from(Assessment)),
        w.db.scalar(select(func.count()).select_from(AssessmentVersion)),
    )
    later = w.visit(w.p1)
    body = error(w.carry(later, migrated.id), 409, "carry_forward_inactive_values")
    assert body["field"] == "from_assessment_id"
    assert body["details"] == {"fields": ["from_assessment_id"]}
    w.db.expire_all()
    assert (
        w.db.scalar(select(func.count()).select_from(Assessment)),
        w.db.scalar(select(func.count()).select_from(AssessmentVersion)),
    ) == before
    assert (
        w.db.scalar(select(func.count()).select_from(Assessment).where(Assessment.visit_id == later.id)) == 0
    )


def test_no_change_onto_another_patients_visit_is_refused(w):
    first = w.filled(w.visit(w.p1))
    body = error(w.carry(w.visit(w.p2), first["id"]), 422, "invalid_value")
    assert body["field"] == "visit_id"


def test_no_change_follows_the_visit_and_one_per_visit_rules(w):
    first = w.filled(w.visit(w.p1))
    error(w.carry(w.visit(w.p1, days_ago=1), first["id"]), 409, "visit_not_today")
    taken = w.visit(w.p1)
    w.filled(taken)
    error(w.carry(taken, first["id"]), 409, "assessment_exists")


# --- AC2: a doctor's update adds a version ---------------------------------------------------------


def test_a_doctors_update_makes_version_two_and_keeps_version_one(w):
    made = w.filled(w.visit(w.p1))
    single = w.q("single_choice")
    answers = w.body(w.visit(w.p2))["answers"]
    answers[0]["option_ids"] = [single["options"][1]["id"]]
    updated = ok(w.update(made, answers=answers), 201)["assessment"]
    assert updated["id"] == made["id"] and updated["number"] == 2 and updated["kind"] == "updated"
    assert updated["version"] == made["version"] + 1
    assert updated["filled_by"] == w.user_ids["doctor"]
    one, two = w.versions(made["id"])
    assert (one.number, one.kind, one.filled_by) == (1, "filled", w.user_ids["reception"])
    assert (two.number, two.kind, two.filled_by) == (2, "updated", w.user_ids["doctor"])
    assert one.filled_at and two.filled_at and two.filled_at >= one.filled_at

    def chosen(version: AssessmentVersion) -> set[int]:
        answer_ids = select(AssessmentAnswer.id).where(AssessmentAnswer.assessment_version_id == version.id)
        return set(
            w.db.scalars(
                select(AssessmentAnswerOption.option_id).where(
                    AssessmentAnswerOption.answer_id.in_(answer_ids)
                )
            )
        )

    assert single["options"][0]["id"] in chosen(one) and single["options"][1]["id"] not in chosen(one)
    assert single["options"][1]["id"] in chosen(two) and single["options"][0]["id"] not in chosen(two)


def test_reception_and_the_manager_may_not_update_by_default(w):
    made = w.filled(w.visit(w.p1))
    error(w.update(made, w.users["reception"]), 403, "forbidden")
    error(w.update(made, w.users["manager"]), 403, "forbidden")
    assert len(w.versions(made["id"])) == 1


def test_an_update_from_an_outdated_copy_is_refused(w):
    made = w.filled(w.visit(w.p1))
    ok(w.update(made), 201)
    error(w.update(made), 409, "stale_record")


def test_an_update_follows_the_fill_checks(w):
    made = w.filled(w.visit(w.p1))
    body = error(w.update(made, primary_concern_id=w.concern_off.id), 422, "invalid_value")
    assert body["field"] == "primary_concern_id"
    answers = w.body(w.visit(w.p2))["answers"][:3]
    error(w.update(made, answers=answers), 422, "required")


def test_an_update_of_a_closed_patient_is_refused(w):
    made = w.filled(w.visit(w.p1))
    close_patient(w.db, w.p1, w.p2, w.world.users["admin"].id)
    error(w.update(made), 409, "patient_closed")


def test_an_update_of_another_branchs_assessment_is_not_found(w):
    made = w.filled(w.visit(w.p1))
    lone = Synthetic(w.db, seed=74).user(
        w.world.organisation, "inv.asm.lonedoc", PASSWORD, roles=[w.world.roles["doctor"]], branches=[w.a2]
    )
    sign_in_limiter.reset()
    error(w.update(made, sign_in(w.client, lone.username)), 404, "not_found")


def test_a_repeated_update_with_one_key_makes_one_version(w):
    made = w.filled(w.visit(w.p1))
    idem = key()
    body = {
        k: v
        for k, v in w.body(w.visit(w.p2)).items()
        if k not in ("visit_id", "template_version_id", "template_version")
    }
    body["version"] = made["version"]
    url = f"{A}/{made['id']}/versions"
    first = w.client.post(url, json=body, headers={**w.users["doctor"], **idem})
    again = w.client.post(url, json=body, headers={**w.users["doctor"], **idem})
    assert first.status_code == again.status_code == 201
    assert again.headers.get("Idempotent-Replay") == "true"
    assert len(w.versions(made["id"])) == 2


# --- AC3: an assessment keeps its own template version ---------------------------------------------


def test_an_assessment_keeps_its_template_version_after_the_template_changed(w):
    old = w.current()
    made = w.filled(w.visit(w.p1))
    changed = payload(old)
    changed[2]["is_active"] = False  # the free-text question is removed
    changed.append({"text": "Invented: sun exposure", "kind": "yes_no", "required": True})
    assert w.save_template(changed)["created"] is True
    new = w.current()
    assert new["id"] != old["id"]
    w.db.expire_all()
    row = w.db.get(Assessment, made["id"])
    assert row is not None and row.template_version_id == old["id"]
    # Version 1's questions are unchanged: the free-text one is still active there.
    assert w.db.get(ChecklistQuestion, w.q("free_text", old)["id"]).is_active is True
    # An update is checked against the assessment's own version: its free-text question still counts,
    # and the new version's question is refused.
    ok(w.update(made, current=old), 201)
    answers = w.body(w.visit(w.p2), old)["answers"]
    answers.append(
        {
            "question_id": next(
                q
                for q in new["questions"]
                if q["kind"] == "yes_no" and q["required"] and q["text"].startswith("Invented: sun")
            )["id"],
            "yes_no": True,
        }
    )
    body = error(
        w.update({**made, "version": made["version"] + 1}, current=old, answers=answers), 422, "invalid_value"
    )
    assert body["field"] == "answers[4].question_id"


# --- AC5: free text masked in the audit row, never in an error body or the log ---------------------


def test_free_text_is_masked_in_the_audit_rows(w):
    made = w.filled(w.visit(w.p1))
    ok(w.update(made), 201)
    rows = w.db.scalars(
        select(AuditLog).where(
            AuditLog.organisation_id == w.org,
            AuditLog.table_name.in_(
                (
                    "assessment",
                    "assessment_version",
                    "assessment_selection",
                    "assessment_answer",
                    "assessment_answer_option",
                )
            ),
        )
    ).all()
    assert {r.table_name for r in rows} >= {"assessment", "assessment_version", "assessment_answer"}
    for row in rows:
        dumped = repr(row.before) + repr(row.after) + repr(row.description)
        assert SECRET_ANSWER not in dumped and SECRET_OBSERVATION not in dumped
    assert any((r.after or {}).get("observations") == MASK for r in rows)
    assert any((r.after or {}).get("text_value") == MASK for r in rows)


def test_a_typed_value_never_reaches_an_error_body_or_the_log(w, caplog):
    caplog.set_level(logging.DEBUG)
    visit = w.visit(w.p1)
    answers = w.body(visit)["answers"]
    yes_no = answers[3]
    refusals = [
        w.fill(w.visit(w.p1, days_ago=1)),
        w.fill(
            visit, answers=[*answers[:3], {"question_id": yes_no["question_id"], "text_value": SECRET_ANSWER}]
        ),
        w.fill(visit, observations=SECRET_OBSERVATION + "\x00"),
        w.fill(
            visit,
            answers=[
                *answers[:2],
                {"question_id": answers[2]["question_id"], "text_value": SECRET_ANSWER * 40},
            ],
        ),
    ]
    for r in refusals:
        assert 400 <= r.status_code < 500, r.text
        assert SECRET_ANSWER not in r.text and SECRET_OBSERVATION not in r.text
    made = w.filled(visit)
    ok(w.update(made), 201)
    ok(w.carry(w.visit(w.p1), made["id"]), 201)
    logged = "\n".join(r.getMessage() for r in caplog.records)
    assert SECRET_ANSWER not in logged and SECRET_OBSERVATION not in logged


# --- AC4: two real sessions -----------------------------------------------------------------------


@dataclass
class Committed:
    actor: Actor
    version_id: int
    counter: int
    question_id: int
    concern_id: int
    patient_id: int
    visit_id: int
    branch_id: int


@contextmanager
def _committed(engine) -> Iterator[Committed]:
    """An invented organisation, clinic branch, doctor, patient with a visit today, a concern, and a
    reception-intake template whose version 1 holds one free-text question, committed; everything
    removed afterwards."""
    with own_session(engine) as setup:
        org_id: int | None = None
        try:
            code = "AS" + uuid.uuid4().hex[:6].upper()
            org = Organisation(code=code, name="Invented Assessment Race Clinic")
            setup.add(org)
            setup.flush()
            org_id = org.id
            branch = Branch(
                organisation_id=org.id, code=code + "1", name="Invented Race Branch", kind="clinic"
            )
            setup.add(branch)
            setup.flush()
            doc = Doctor(organisation_id=org.id, name="Dr Invented Asmrace")
            person = Patient(
                organisation_id=org.id,
                branch_id=branch.id,
                patient_number=f"{code}P",
                full_name="Invented Asmrace Person",
                mobile="+919000072301",
            )
            template = ChecklistTemplate(
                organisation_id=org.id, name="Invented Intake", use="reception_intake"
            )
            concern = Concern(organisation_id=org.id, name="Invented Race Concern")
            setup.add_all([doc, person, template, concern])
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
                actor, version.id, version.version, question.id, concern.id, person.id, visit.id, branch.id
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
                    Branch,
                ):
                    setup.execute(delete(model).where(model.organisation_id == org_id))
                setup.execute(delete(Organisation).where(Organisation.id == org_id))
            setup.commit()


def _fill(c: Committed):
    from app.modules.assessments import service
    from app.modules.assessments.schemas import FillIn

    body = FillIn.model_validate(
        {
            "visit_id": c.visit_id,
            "template_version_id": c.version_id,
            "template_version": c.counter,
            "primary_concern_id": c.concern_id,
            "answers": [{"question_id": c.question_id, "text_value": "Invented: none"}],
        }
    )
    return lambda s: service.fill(s, c.actor, body)


def _update(c: Committed, assessment_id: int, version: int):
    from app.modules.assessments import service
    from app.modules.assessments.schemas import UpdateIn

    body = UpdateIn.model_validate(
        {
            "version": version,
            "primary_concern_id": c.concern_id,
            "answers": [{"question_id": c.question_id, "text_value": "Invented: pollen"}],
        }
    )
    return lambda s: service.add_version(s, c.actor, assessment_id, body)


def _count(engine, model: Any, **where: Any) -> int:
    with own_session(engine) as check:
        query = select(func.count()).select_from(model)
        for name, value in where.items():
            query = query.where(getattr(model, name) == value)
        return int(check.scalar(query) or 0)


def test_two_simultaneous_fills_of_one_visit_give_one_assessment(engine):
    with _committed(engine) as c:
        first, second, waited, _ = race(engine, c, _fill(c), _fill(c))
        assert first == "ok"
        assert waited, "the second fill did not wait for the first"
        assert second == "assessment_exists"
        assert _count(engine, Assessment, visit_id=c.visit_id) == 1


def test_two_simultaneous_updates_give_one_version_and_one_stale_record(engine):
    with _committed(engine) as c:
        with own_session(engine) as s:
            made = _fill(c)(s)["assessment"]
            s.commit()
        first, second, waited, _ = race(
            engine, c, _update(c, made["id"], made["version"]), _update(c, made["id"], made["version"])
        )
        assert first == "ok"
        assert waited, "the second update did not wait for the first"
        assert second == "stale_record"
        assert _count(engine, AssessmentVersion, assessment_id=made["id"]) == 2
