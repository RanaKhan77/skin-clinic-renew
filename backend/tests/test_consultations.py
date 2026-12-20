"""Consultations: schema, rights, start, journey links and the inline diagnosis keyword (F-09-T1; task #79;
PRD #78 req. 3, 5, 13, 14, 16; REQ-CON-003, REQ-CON-004; BR-CON-016; D-09, D-33; AC-CON-04; tech spec #78
§Architecture, §Contracts, §Testing T1; Open architecture decisions 1, 3, 6, 7, 8).

AC1 the migration's twelve tables; AC2 start only for today's visit of one's own doctor at the active
branch, one per visit (also under two simultaneous starts), isolation; AC3 any Active journey of the
patient at the branch links (decision 6) while F-10's view of another doctor's journey stays 404, unlink
refused with items, a journey started from the consultation; AC4 an inline keyword offered to every
doctor; AC5 the four codes on their routes with the decided defaults, masking, no DELETE route. Every
name, number and text is invented (inv#8).
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from sqlalchemy import delete, func, inspect, select, text
from sqlalchemy.orm import Session

from app.core.permissions import ACCESS_ATTR, DEFAULT_ROLES, MODULE_TITLES, PERMISSIONS
from app.core.request_context import Actor
from app.main import create_app
from app.modules.access.models import AppUser
from app.modules.audit.activity import TABLE_LABELS
from app.modules.audit.models import AuditLog
from app.modules.audit.service import MASK
from app.modules.consultations.models import Consultation, ConsultationDiagnosis, ConsultationJourney
from app.modules.journeys.models import JourneyEvent, TreatmentJourney
from app.modules.masters.models.clinical import DiagnosisKeyword
from app.modules.masters.models.doctors import Doctor, DoctorBranch
from app.modules.org.models import Branch, Organisation
from app.modules.patients.models import Patient, Visit
from tests.appointments_support import close_patient, error, ok, outside_branch, today
from tests.conftest import sign_in
from tests.consultations_support import (
    API,
    BRANCH_HEADER,
    CONSULTATIONS,
    SECRET_ALLERGY,
    Scene,
    build,
    key,
)
from tests.journeys_support import own_session, race

TABLES = (
    "consultation",
    "consultation_version",
    "consultation_journey",
    "consultation_vital",
    "consultation_diagnosis",
    "consultation_procedure",
    "prescription",
    "prescription_line",
    "investigation_order",
    "follow_up",
    "voice_note",
    "voice_note_text",
)

CODES = {
    "consultations.view": ("admin", "manager", "doctor", "procedure_staff"),
    "consultations.write": ("admin", "doctor"),
    "consultations.amend": ("admin", "doctor"),
    "consultations.amend_all": ("admin",),
}

# (method, path under /api/v1) -> the one permission that guards it (the routes of T1).
ROUTES = {
    ("POST", "/consultations"): "consultations.write",
    ("GET", "/consultations/{consultation_id}"): "consultations.view",
    ("POST", "/consultations/{consultation_id}/journeys"): "consultations.write",
    ("POST", "/consultations/{consultation_id}/journeys/start"): "consultations.write",
    ("POST", "/consultations/{consultation_id}/journeys/{journey_id}/unlink"): "consultations.write",
    ("POST", "/consultations/diagnosis-keywords"): "consultations.write",
}


@pytest.fixture
def c(client, db, world) -> Scene:
    return build(client, db, world)


def _routes() -> list[tuple[str, str, APIRoute]]:
    found = []
    for ctx in iter_route_contexts(create_app().routes):
        route = ctx.original_route
        if isinstance(route, APIRoute) and ctx.path.startswith(CONSULTATIONS):
            for method in sorted(route.methods):
                found.append((method, ctx.path.removeprefix(API), route))
    return found


def _rule(route: APIRoute) -> tuple[str, Any]:
    def walk(dependant) -> list[tuple[str, Any]]:
        found = []
        for dep in dependant.dependencies:
            rule = getattr(dep.call, ACCESS_ATTR, None)
            if rule:
                found.append(rule)
            found.extend(walk(dep))
        return found

    rules = walk(route.dependant)
    assert len(rules) == 1, rules
    return rules[0]


# --- AC1: the migration ------------------------------------------------------------------------------


def test_the_migration_creates_the_twelve_tables_with_shared_columns_and_keys(engine):
    insp = inspect(engine)
    assert set(TABLES) <= set(insp.get_table_names())
    for table in TABLES:
        cols = {col["name"] for col in insp.get_columns(table)}
        assert {
            "id",
            "organisation_id",
            "branch_id",
            "version",
            "is_active",
            "created_by",
            "updated_by",
            "legacy_source",
            "legacy_table",
            "legacy_id",
        } <= cols, table
        assert f"uq_{table}_legacy" in {ix["name"] for ix in insp.get_indexes(table)}, table
        for fk in insp.get_foreign_keys(table):
            assert fk["options"].get("ondelete") == "RESTRICT", (table, fk["name"])
    with engine.connect() as conn:
        visit_index = conn.execute(
            text("SELECT indexdef FROM pg_indexes WHERE indexname = 'uq_consultation_visit'")
        ).scalar_one()
    assert "UNIQUE" in visit_index and "is_active" in visit_index and "visit_id IS NOT NULL" in visit_index
    procedure_cols = {col["name"] for col in insp.get_columns("consultation_procedure")}
    line_cols = {col["name"] for col in insp.get_columns("prescription_line")}
    assert {"acted_on_at", "acted_on_kind"} <= procedure_cols & line_cols
    consultation = {col["name"]: col for col in insp.get_columns("consultation")}
    assert consultation["visit_id"]["nullable"] and consultation["doctor_id"]["nullable"]
    checks = {ck["name"] for ck in insp.get_check_constraints("consultation")}
    assert {"ck_consultation_visit_unless_migration", "ck_consultation_doctor_unless_migration"} <= checks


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
        f"{t.name}.{col.name}"
        for t in Base.metadata.sorted_tables
        if t.name in TABLES
        for col in t.c
        if col.name not in shared and not col.info.get("source")
    ]
    assert empty == []


def test_a_clinic_consultation_needs_its_visit_and_doctor(c):
    row = Consultation(
        organisation_id=c.org, branch_id=c.a1.id, patient_id=c.p1.id, consulted_on=today(), origin="clinic"
    )
    c.db.add(row)
    with pytest.raises(Exception, match="unless_migration"), c.db.begin_nested():
        c.db.flush()


# --- AC2: start ---------------------------------------------------------------------------------------


def test_a_doctor_starts_the_consultation_of_todays_visit_of_their_own(c):
    visit = c.visit(c.p1)
    made = c.started(visit)
    assert made["visit_id"] == visit.id and made["patient_id"] == c.p1.id and made["status"] == "draft"
    row = c.stored(made["id"])
    assert (row.doctor_id, row.branch_id, row.origin, row.consulted_on) == (
        c.d1.id,
        c.a1.id,
        "clinic",
        today(),
    )
    assert row.submitted_version == 0 and made["version"] == row.version


def test_a_repeated_start_returns_the_one_consultation(c):
    visit = c.visit(c.p1)
    idem = key()
    first = ok(c.start(visit, idem=idem), 201)["consultation"]
    replay = c.start(visit, idem=idem)
    assert replay.status_code == 201 and replay.json()["consultation"]["id"] == first["id"]
    again = ok(c.start(visit), 200)["consultation"]
    assert again["id"] == first["id"]
    count = c.db.scalar(
        select(func.count()).select_from(Consultation).where(Consultation.visit_id == visit.id)
    )
    assert count == 1


def test_another_doctors_visit_is_refused_not_your_patient(c):
    error(c.start(c.visit(c.p1, with_doctor=c.d2)), 403, "not_your_patient")
    error(c.start(c.visit(c.p1), c.users["unlinked_doctor"]), 403, "not_your_patient")
    error(c.start(c.visit(c.p1), c.admin), 403, "not_your_patient")  # the administrator has no doctor


def test_a_visit_not_today_or_at_another_branch_is_refused(c):
    error(c.start(c.visit(c.p1, days_ago=1)), 409, "visit_not_today")
    error(c.start(c.visit(c.p1, branch=c.a2)), 409, "visit_not_today")  # held, but not the active branch


def test_a_visit_at_a_branch_the_user_does_not_hold_is_not_found(c):
    error(c.start(c.visit(c.p1, branch=c.a2), c.users["doctor2"]), 404, "not_found")


def test_a_closed_or_inactive_patient_is_refused(c):
    visit = c.visit(c.p1)
    close_patient(c.db, c.p1, c.p2, c.world.users["admin"].id)
    error(c.start(visit), 409, "patient_closed")
    visit2 = c.visit(c.p2)
    c.p2.is_active = False
    c.db.flush()
    error(c.start(visit2), 409, "patient_inactive")


def test_an_outside_location_is_refused(c):
    camp = outside_branch(c.db, c.world)
    d3 = c.new_doctor("Dr Invented Campwell")
    doctor = c.user(role="doctor", doctor_id=d3.id, branches=[c.a1, camp])
    error(
        c.start(c.visit(c.p1, with_doctor=d3), {**doctor, BRANCH_HEADER: str(camp.id)}),
        409,
        "outside_location",
    )


def test_another_organisations_visit_is_not_found(c, other_world):
    ob = other_world.branches[0]
    other_doctor = Doctor(organisation_id=other_world.organisation.id, name="Dr Invented Faraway")
    other_patient = Patient(
        organisation_id=other_world.organisation.id,
        branch_id=ob.id,
        patient_number="ZCNX1",
        full_name="Invented Faraway Person",
        mobile="+919000081901",
    )
    c.db.add_all([other_doctor, other_patient])
    c.db.flush()
    visit = Visit(
        organisation_id=other_world.organisation.id,
        branch_id=ob.id,
        patient_id=other_patient.id,
        visit_number="OP-CN-X1",
        visited_at=datetime.now(UTC),
        doctor_id=other_doctor.id,
    )
    c.db.add(visit)
    c.db.flush()
    error(c.start(visit), 404, "not_found")


@pytest.mark.parametrize("role", ["reception", "pharmacist", "manager", "procedure_staff"])
def test_roles_without_the_write_code_cannot_start(c, role):
    error(c.start(c.visit(c.p1), c.users[role]), 403, "forbidden")


def test_allergies_come_from_the_latest_submitted_consultation_and_never_reach_the_answer(c):
    def earlier(days_ago: int, allergies: str, submitted: bool) -> None:
        visit = c.visit(c.p1, days_ago=days_ago)
        c.db.add(
            Consultation(
                organisation_id=c.org,
                branch_id=c.a1.id,
                patient_id=c.p1.id,
                visit_id=visit.id,
                doctor_id=c.d2.id,
                consulted_on=today() - timedelta(days=days_ago),
                status="submitted" if submitted else "draft",
                submitted_version=1 if submitted else 0,
                allergies=allergies,
            )
        )
        c.db.flush()

    earlier(30, "Invented older allergy", True)
    earlier(10, SECRET_ALLERGY, True)
    earlier(5, "Invented draft allergy", False)  # never submitted: not copied
    r = c.start(c.visit(c.p1))
    made = ok(r, 201)["consultation"]
    assert SECRET_ALLERGY not in r.text
    assert c.stored(made["id"]).allergies == SECRET_ALLERGY
    fresh = c.started(c.visit(c.p2))
    assert c.stored(fresh["id"]).allergies is None


def test_the_allergies_copied_at_start_are_masked_in_the_audit_row(c):
    c.db.add(
        Consultation(
            organisation_id=c.org,
            branch_id=c.a1.id,
            patient_id=c.p1.id,
            visit_id=c.visit(c.p1, days_ago=3).id,
            doctor_id=c.d1.id,
            consulted_on=today() - timedelta(days=3),
            status="submitted",
            submitted_version=1,
            allergies=SECRET_ALLERGY,
        )
    )
    c.db.flush()
    made = c.started(c.visit(c.p1))
    row = c.db.scalar(
        select(AuditLog).where(
            AuditLog.table_name == "consultation",
            AuditLog.record_id == str(made["id"]),
            AuditLog.action == "insert",
        )
    )
    assert row is not None and row.after["allergies"] == MASK
    assert SECRET_ALLERGY not in str(row.after)


# --- AC2: two simultaneous starts (two real sessions) -------------------------------------------------


@dataclass
class Committed:
    actor: Actor
    visit_id: int


@contextmanager
def _committed(engine) -> Iterator[Committed]:
    """An invented organisation, clinic branch, doctor, a user linked to the doctor, a patient and today's
    visit, committed (audit off); everything removed afterwards."""
    with own_session(engine) as setup:
        org_id: int | None = None
        try:
            code = "CN" + uuid.uuid4().hex[:6].upper()
            org = Organisation(code=code, name="Invented Consultation Race Clinic")
            setup.add(org)
            setup.flush()
            org_id = org.id
            branch = Branch(
                organisation_id=org.id, code=code + "1", name="Invented Race Branch", kind="clinic"
            )
            race_doctor = Doctor(organisation_id=org.id, name="Dr Invented Racewell")
            setup.add_all([branch, race_doctor])
            setup.flush()
            setup.add(DoctorBranch(organisation_id=org.id, branch_id=branch.id, doctor_id=race_doctor.id))
            user = AppUser(
                organisation_id=org.id,
                username=f"{code.lower()}.doc",
                full_name="Invented Race User",
                doctor_id=race_doctor.id,
            )
            person = Patient(
                organisation_id=org.id,
                branch_id=branch.id,
                patient_number=f"{code}P",
                full_name="Invented Racewell Person",
                mobile="+919000081801",
            )
            setup.add_all([user, person])
            setup.flush()
            visit = Visit(
                organisation_id=org.id,
                branch_id=branch.id,
                patient_id=person.id,
                visit_number=f"{code}-OP1",
                visited_at=datetime.now(UTC),
                doctor_id=race_doctor.id,
            )
            setup.add(visit)
            setup.flush()
            actor = Actor(
                user_id=user.id,
                organisation_id=org.id,
                branch_ids=frozenset({branch.id}),
                all_branches=False,
                active_branch_id=branch.id,
                permissions=frozenset(PERMISSIONS),
            )
            setup.commit()
            yield Committed(actor, visit.id)
        finally:
            setup.rollback()
            if org_id is not None:
                for model in (Consultation, Visit, Patient, AppUser, DoctorBranch, Doctor, Branch):
                    setup.execute(delete(model).where(model.organisation_id == org_id))
                setup.execute(delete(Organisation).where(Organisation.id == org_id))
            setup.commit()


def test_two_simultaneous_starts_give_one_consultation(engine):
    from app.modules.consultations import service
    from app.modules.consultations.schemas import StartIn

    with _committed(engine) as cm:

        def start(s: Session) -> Any:
            return service.start(s, cm.actor, StartIn(visit_id=cm.visit_id))

        first, second, waited, answer = race(engine, cm, start, start)
        assert (first, second) == ("ok", "ok")
        assert waited, "the second start did not wait for the first's lock on the patient"
        assert answer["created"] is False
        with own_session(engine) as check:
            rows = check.scalars(select(Consultation.id).where(Consultation.visit_id == cm.visit_id)).all()
        assert len(rows) == 1 and answer["consultation"]["id"] == rows[0]


# --- AC3: journeys ------------------------------------------------------------------------------------


def test_a_doctor_links_another_doctors_active_journey_seeing_only_its_label_and_doctor(c):
    theirs = c.journey(c.p1, with_doctor=c.d2)
    made = c.started(c.visit(c.p1))
    detail = ok(c.get(made["id"]))["consultation"]
    entry = next(j for j in detail["linkable_journeys"] if j["id"] == theirs.id)
    assert set(entry) == {"id", "label", "doctor"}
    assert entry == {"id": theirs.id, "label": c.treatment.name, "doctor": c.d2.name}
    linked = ok(c.link(made["id"], theirs.id), 201)
    assert linked["consultation"]["version"] == c.version(made["id"])
    detail = ok(c.get(made["id"]))["consultation"]
    assert [j["journey_id"] for j in detail["journeys"]] == [theirs.id]
    assert all(j["id"] != theirs.id for j in detail["linkable_journeys"])
    # F-10's own-journey rule still hides the journey itself from this doctor.
    error(c.client.get(f"{API}/journeys/{theirs.id}", headers=c.users["doctor"]), 404, "not_found")


def test_linking_moves_the_consultation_version_and_a_stale_copy_is_refused(c):
    made = c.started(c.visit(c.p1))
    journey = c.journey(c.p1)
    error(c.link(made["id"], journey.id, version=made["version"] + 5), 409, "stale_record")
    before = c.version(made["id"])
    ok(c.link(made["id"], journey.id), 201)
    assert c.version(made["id"]) == before + 1
    error(c.link(made["id"], c.journey(c.p1).id, version=before), 409, "stale_record")


@pytest.mark.parametrize("status", ["on_hold", "completed", "discontinued"])
def test_a_journey_that_is_not_active_is_refused(c, status):
    made = c.started(c.visit(c.p1))
    error(c.link(made["id"], c.journey(c.p1, status=status).id), 409, "journey_not_active")


def test_another_patients_branchs_or_organisations_journey_is_not_found(c, other_world):
    made = c.started(c.visit(c.p1))
    error(c.link(made["id"], c.journey(c.p2).id), 404, "not_found")
    error(c.link(made["id"], c.journey(c.p1, branch=c.a2).id), 404, "not_found")
    ob = other_world.branches[0]
    other = TreatmentJourney(
        organisation_id=other_world.organisation.id,
        branch_id=ob.id,
        patient_id=c.p1.id,
        treatment_category_id=c.cat.id,
        doctor_id=c.d1.id,
        start_date=today(),
        status="active",
        origin="patient",
    )
    c.db.add(other)
    c.db.flush()
    error(c.link(made["id"], other.id), 404, "not_found")
    assert c.db.scalar(select(func.count()).select_from(ConsultationJourney)) == 0


def test_only_the_author_links_a_journey(c):
    made = c.started(c.visit(c.p1))
    journey = c.journey(c.p1)
    # Another doctor does not see a draft never submitted (404); once it was submitted and is reopened
    # they read it but cannot change it (403 not_your_patient).
    error(c.link(made["id"], journey.id, c.users["doctor2"]), 404, "not_found")
    admin_id = c.world.users["admin"].id
    row = c.stored(made["id"])
    row.status, row.submitted_version = "reopened", 1
    row.reopen_reason, row.reopened_by, row.reopened_at = (
        "Invented reason",
        admin_id,
        datetime.now(UTC),
    )
    c.db.flush()
    error(c.link(made["id"], journey.id, c.users["doctor2"]), 403, "not_your_patient")
    ok(c.link(made["id"], journey.id), 201)  # the author edits the reopened consultation


def test_unlink_is_refused_while_an_item_carries_the_journey(c):
    made = c.started(c.visit(c.p1))
    tagged, free = c.journey(c.p1), c.journey(c.p1, with_doctor=c.d2)
    ok(c.link(made["id"], tagged.id), 201)
    ok(c.link(made["id"], free.id), 201)
    c.db.add(
        ConsultationDiagnosis(
            organisation_id=c.org,
            branch_id=c.a1.id,
            consultation_id=made["id"],
            text="Invented diagnosis",
            journey_id=tagged.id,
        )
    )
    c.db.flush()
    error(c.unlink(made["id"], tagged.id), 409, "journey_has_items")
    ok(c.unlink(made["id"], free.id))
    links = c.db.scalars(
        select(ConsultationJourney).where(ConsultationJourney.consultation_id == made["id"])
    ).all()
    assert {(link.journey_id, link.is_active) for link in links} == {(tagged.id, True), (free.id, False)}
    error(c.unlink(made["id"], free.id), 404, "not_found")  # no longer linked


def test_a_journey_started_from_the_consultation_is_linked_with_origin_consultation(c):
    made = c.started(c.visit(c.p1))
    answer = ok(c.start_journey(made["id"]), 201)
    journey = c.db.get(TreatmentJourney, answer["journey"]["id"])
    assert journey is not None
    assert (journey.origin, journey.patient_id, journey.doctor_id, journey.branch_id) == (
        "consultation",
        c.p1.id,
        c.d1.id,
        c.a1.id,
    )
    link = c.db.scalar(select(ConsultationJourney).where(ConsultationJourney.journey_id == journey.id))
    assert link is not None and link.consultation_id == made["id"] and link.started_here is True
    assert c.db.scalar(
        select(func.count()).select_from(JourneyEvent).where(JourneyEvent.journey_id == journey.id)
    )
    assert answer["consultation"]["version"] == c.version(made["id"])


def test_starting_a_journey_needs_journeys_create(c):
    d3 = c.new_doctor("Dr Invented Plainwrite")
    writer = c.user(permissions=["consultations.view", "consultations.write"], doctor_id=d3.id)
    made = c.started(c.visit(c.p1, with_doctor=d3), writer)
    error(c.start_journey(made["id"], writer), 403, "forbidden")
    assert c.db.scalar(select(func.count()).select_from(TreatmentJourney)) == 0


def test_f10_refusals_pass_through_a_journey_started_from_the_consultation(c):
    made = c.started(c.visit(c.p1))
    error(c.start_journey(made["id"], treatment_category_id=None), 422, "required")


def test_with_journeys_switched_off_linking_and_starting_are_refused(c, set_setting):
    made = c.started(c.visit(c.p1))
    journey = c.journey(c.p1)
    set_setting("journeys.enabled", False, organisation_id=c.org, branch_id=c.a1.id)
    error(c.link(made["id"], journey.id), 409, "journeys_disabled")
    error(c.start_journey(made["id"]), 409, "journeys_disabled")
    detail = ok(c.get(made["id"]))["consultation"]
    assert detail["journeys_enabled"] is False and detail["linkable_journeys"] == []


# --- AC4: the inline diagnosis keyword (AC-CON-04) ----------------------------------------------------


def test_an_inline_keyword_is_created_once_and_offered_to_every_doctor(c):
    from app.modules.masters.service import active_options

    made = ok(c.post("/diagnosis-keywords", {"name": "Invented Keratovell"}), 201)["keyword"]
    again = ok(c.post("/diagnosis-keywords", {"name": "invented KERATOVELL"}, c.users["doctor2"]), 200)[
        "keyword"
    ]
    assert again["id"] == made["id"]
    count = c.db.scalar(
        select(func.count()).select_from(DiagnosisKeyword).where(DiagnosisKeyword.organisation_id == c.org)
    )
    assert count == 1
    second = Actor(
        user_id=None, organisation_id=c.org, branch_ids=frozenset({c.a1.id}), active_branch_id=c.a1.id
    )
    assert made["id"] in {row.id for row in active_options(c.db, second, "diagnosis-keywords")}
    audit = c.db.scalar(
        select(AuditLog).where(
            AuditLog.table_name == "diagnosis_keyword", AuditLog.record_id == str(made["id"])
        )
    )
    assert audit is not None and audit.action == "insert"


@contextmanager
def _committed_org(engine) -> Iterator[Actor]:
    """An invented organisation with one clinic branch, committed (audit off); removed afterwards with its
    diagnosis keywords."""
    with own_session(engine) as setup:
        org_id: int | None = None
        try:
            code = "CK" + uuid.uuid4().hex[:6].upper()
            org = Organisation(code=code, name="Invented Keyword Race Clinic")
            setup.add(org)
            setup.flush()
            org_id = org.id
            branch = Branch(
                organisation_id=org.id, code=code + "1", name="Invented Keyword Branch", kind="clinic"
            )
            setup.add(branch)
            setup.flush()
            actor = Actor(
                user_id=None,
                organisation_id=org.id,
                branch_ids=frozenset({branch.id}),
                active_branch_id=branch.id,
                permissions=frozenset(PERMISSIONS),
            )
            setup.commit()
            yield actor
        finally:
            setup.rollback()
            if org_id is not None:
                setup.execute(delete(DiagnosisKeyword).where(DiagnosisKeyword.organisation_id == org_id))
                setup.execute(delete(Branch).where(Branch.organisation_id == org_id))
                setup.execute(delete(Organisation).where(Organisation.id == org_id))
            setup.commit()


@dataclass
class _KeywordRace:
    actor: Actor


def test_two_simultaneous_inline_adds_of_one_name_give_one_keyword_and_the_second_gets_it(engine):
    """Review F1: the second add waits on the unique name of the first and then answers the existing
    keyword (200), never a server error."""
    from app.modules.consultations import service
    from app.modules.consultations.schemas import KeywordIn

    with _committed_org(engine) as actor:

        def add(s: Session) -> Any:
            return service.add_keyword(s, actor, KeywordIn(name="Invented Racekeyword"))

        first, second, waited, answer = race(engine, _KeywordRace(actor), add, add)
        assert first == "ok"
        assert waited, "the second add did not wait on the first's unique name"
        assert second == "ok", second
        assert answer["created"] is False
        with own_session(engine) as check:
            ids = check.scalars(
                select(DiagnosisKeyword.id).where(DiagnosisKeyword.organisation_id == actor.organisation_id)
            ).all()
        assert len(ids) == 1 and answer["keyword"]["id"] == ids[0]


def test_an_inactive_keyword_is_refused_value_inactive(c):
    c.db.add(DiagnosisKeyword(organisation_id=c.org, name="Invented Retired Keyword", is_active=False))
    c.db.flush()
    error(c.post("/diagnosis-keywords", {"name": "invented retired keyword"}), 409, "value_inactive")


def test_an_inline_keyword_needs_a_name_and_the_write_code(c):
    error(c.post("/diagnosis-keywords", {"name": "  "}), 422, "required")
    error(c.post("/diagnosis-keywords", {"name": "Invented Keyword"}, c.users["reception"]), 403, "forbidden")
    error(
        c.post("/diagnosis-keywords", {"name": "Invented Keyword"}, c.users["procedure_staff"]),
        403,
        "forbidden",
    )


# --- AC5: rights, isolation, masking -------------------------------------------------------------------


def test_the_four_codes_are_declared_with_the_decided_defaults():
    for code, roles in CODES.items():
        assert PERMISSIONS[code][0] == "consultations"
        assert set(DEFAULT_ROLES[code]) == set(roles), code
    assert MODULE_TITLES["consultations"] == "Doctor consultation"
    assert not any(code.startswith("consultations.") for code in DEFAULT_ROLES.get("reception", ()))


def test_every_t1_route_has_its_one_rule_and_there_is_no_delete_route():
    found = {(method, path): route for method, path, route in _routes()}
    for (method, path), code in ROUTES.items():
        assert (method, path) in found, (method, path)
        assert _rule(found[(method, path)]) == ("permission", code), (method, path)
    assert not any(method == "DELETE" for method, _ in found)


def test_reception_and_pharmacist_cannot_read_a_consultation(c):
    made = c.started(c.visit(c.p1))
    for role in ("reception", "pharmacist"):
        error(c.get(made["id"], c.users[role]), 403, "forbidden")


def test_another_organisations_or_branchs_consultation_is_not_found(c, other_world):
    made = c.started(c.visit(c.p1, branch=c.a2), {**c.users["doctor"], BRANCH_HEADER: str(c.a2.id)})
    journey = c.journey(c.p1, branch=c.a2)
    outsider = c.users["doctor2"]  # holds A1 only
    error(c.get(made["id"], outsider), 404, "not_found")
    error(c.link(made["id"], journey.id, outsider), 404, "not_found")
    error(c.unlink(made["id"], journey.id, outsider), 404, "not_found")
    error(c.start_journey(made["id"], outsider), 404, "not_found")
    stranger = sign_in(c.client, other_world.users["admin"].username)
    error(c.get(made["id"], stranger), 404, "not_found")
    error(c.link(made["id"], journey.id, stranger), 404, "not_found")


def test_a_never_submitted_draft_is_read_only_by_its_author(c):
    made = c.started(c.visit(c.p1))
    ok(c.get(made["id"]))
    error(c.get(made["id"], c.users["doctor2"]), 404, "not_found")
    error(c.get(made["id"], c.users["manager"]), 404, "not_found")


def test_the_twelve_tables_have_activity_labels():
    for table in TABLES:
        assert table in TABLE_LABELS, table


def test_write_answers_carry_no_clinical_text(c):
    made = c.started(c.visit(c.p1))
    assert set(made) <= {"id", "visit_id", "patient_id", "doctor_id", "status", "version", "consulted_on"}
