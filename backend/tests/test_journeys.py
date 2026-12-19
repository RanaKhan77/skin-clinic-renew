"""Treatment journeys: schema, rights, start, edit, status moves, notes and the switch (F-10-T1; task #63;
PRD #62 req. 1 to 6, 3a, 8, 10, 15 to 18, 20, 21, 23; tech spec #62 §Testing T1).

AC1 the migration (two flags, four tables, the foreign key and its guard); AC2 every check of Start
and Edit; AC3 the eleven codes on their routes, the role defaults and the own-journey rule; AC4 the
branch switch and two simultaneous status changes; AC5 append-only notes masked in the audit row and
no DELETE route. Every name, number and mobile is invented (inv#8).
"""

import importlib.util
import threading
import time as clock
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient
from sqlalchemy import Connection, delete, func, inspect, select, text
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.permissions import ACCESS_ATTR, DEFAULT_ROLES, MODULE_TITLES, PERMISSIONS
from app.core.ratelimit import sign_in_limiter
from app.core.request_context import Actor
from app.devdata.synthetic import Synthetic, SyntheticWorld
from app.main import create_app
from app.modules.access.models import AppUser
from app.modules.appointments import rules as appointment_rules
from app.modules.appointments.models import Appointment
from app.modules.audit.models import AuditLog
from app.modules.audit.service import MASK
from app.modules.journeys.models import JourneyEvent, JourneyNote, JourneySession, TreatmentJourney
from app.modules.masters.models.doctors import Doctor, DoctorBranch
from app.modules.masters.models.lists import AppointmentType
from app.modules.masters.models.treatments import ProcedureMaster, TreatmentCategory
from app.modules.org.models import Branch, Organisation
from app.modules.patients.models import Patient
from app.modules.settings.models import SettingValue
from tests.appointments_support import (
    ZONE,
    close_patient,
    consultation_id,
    doctor,
    error,
    ok,
    outside_branch,
    patient,
    today,
)
from tests.conftest import BACKEND, PASSWORD, TEST_URI, sign_in

API = "/api/v1"
J = f"{API}/journeys"
BRANCH_HEADER = "x-branch-id"
SECRET_NOTE = "Invented note Zorvellian 4471"  # must never reach the activity history

CODES = {
    "journeys.view": ("admin", "manager", "reception", "doctor", "procedure_staff"),
    "journeys.view_all": ("admin", "manager", "reception", "procedure_staff"),
    "journeys.create": ("admin", "doctor"),
    "journeys.edit": ("admin", "doctor"),
    "journeys.close": ("admin", "doctor"),
    "journeys.cancel": ("admin", "doctor"),
    "journeys.reopen": ("admin", "doctor"),
    "journeys.notes.view": ("admin", "manager", "doctor", "procedure_staff"),
    "journeys.notes.create": ("admin", "doctor", "procedure_staff"),
    "journeys.sessions.view": ("admin", "manager", "doctor", "procedure_staff"),
    "journeys.sessions.complete": ("admin", "doctor", "procedure_staff"),
}

# (method, path under /api/v1) -> the one permission that guards it.
WRITE_ROUTES = {
    ("POST", "/journeys"): "journeys.create",
    ("PATCH", "/journeys/{journey_id}"): "journeys.edit",
    ("POST", "/journeys/{journey_id}/hold"): "journeys.edit",
    ("POST", "/journeys/{journey_id}/resume"): "journeys.edit",
    ("POST", "/journeys/{journey_id}/complete"): "journeys.close",
    ("POST", "/journeys/{journey_id}/discontinue"): "journeys.cancel",
    ("POST", "/journeys/{journey_id}/reopen"): "journeys.reopen",
    ("POST", "/journeys/{journey_id}/notes"): "journeys.notes.create",
    # F-10-T3: the session actions.
    ("POST", "/journeys/{journey_id}/sessions/{session_id}/complete"): "journeys.sessions.complete",
    ("POST", "/journeys/{journey_id}/sessions"): "journeys.edit",
    ("POST", "/journeys/{journey_id}/sessions/{session_id}/undo"): "journeys.edit",
}


# F-10-T4: the one POST that only reads (the Treatments list; a patient search never travels in a URL).
READ_POSTS = {("POST", "/journeys/search")}


def read_url(path: str, journey: dict[str, Any]) -> str:
    """A URL of a GET route of the module for ``journey``: its id, and the patient the picker needs."""
    url = API + path.replace("{journey_id}", str(journey["id"]))
    return url + f"?patient_id={journey['patient_id']}" if path == "/journeys/active" else url


def key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


@dataclass
class World:
    client: TestClient
    db: Session
    world: SyntheticWorld
    admin: dict[str, str]
    a1: Branch
    a2: Branch
    d1: Doctor  # A1; linked to the doctor user
    d2: Doctor  # A1; another doctor
    d3: Doctor  # A2 only
    cat: TreatmentCategory
    cat2: TreatmentCategory
    cat_off: TreatmentCategory
    t1: ProcedureMaster  # clinical, of cat
    t1b: ProcedureMaster  # clinical, of cat
    t_other: ProcedureMaster  # clinical, of cat2
    t_money: ProcedureMaster  # not clinical, of cat
    t_off: ProcedureMaster  # inactive, of cat
    p1: Patient
    p2: Patient
    users: dict[str, dict[str, str]]
    gen: Synthetic

    def user(
        self, *, role: str | None = None, permissions: list[str] | None = None, doctor_id: int | None = None
    ) -> dict[str, str]:
        """Sign in a new user at A1 with a seeded role or a new role holding ``permissions``."""
        name = f"inv.{uuid.uuid4().hex[:10]}"
        org = self.world.organisation
        held = (
            self.world.roles[role] if role else self.gen.role(org, name.replace(".", "_"), permissions or [])
        )
        made = self.gen.user(org, name, PASSWORD, roles=[held], branches=[self.a1])
        if doctor_id is not None:
            made.doctor_id = doctor_id
            self.db.flush()
        sign_in_limiter.reset()  # many invented users sign in from one address in a test
        return sign_in(self.client, made.username)

    @property
    def org(self) -> int:
        return self.world.organisation.id

    def body(self, **over: Any) -> dict[str, Any]:
        values: dict[str, Any] = {
            "patient_id": self.p1.id,
            "treatment_category_id": self.cat.id,
            "treatment_id": self.t1.id,
            "doctor_id": self.d1.id,
            "start_date": today().isoformat(),
            "planned_sessions": 6,
        }
        values.update(over)
        return {k: v for k, v in values.items() if v is not None}

    def start(self, headers: dict[str, str] | None = None, idem: dict[str, str] | None = None, **over: Any):
        return self.client.post(
            J, json=self.body(**over), headers={**(headers or self.admin), **(idem or key())}
        )

    def started(self, headers: dict[str, str] | None = None, **over: Any) -> dict[str, Any]:
        return ok(self.start(headers, **over), 201)["journey"]

    def act(self, jid: int, action: str, body: dict[str, Any], headers: dict[str, str] | None = None):
        return self.client.post(
            f"{J}/{jid}/{action}", json=body, headers={**(headers or self.admin), **key()}
        )

    def patch(self, jid: int, body: dict[str, Any], headers: dict[str, str] | None = None):
        return self.client.patch(f"{J}/{jid}", json=body, headers=headers or self.admin)

    def row(self, jid: int) -> TreatmentJourney:
        self.db.expire_all()
        found = self.db.get(TreatmentJourney, jid)
        assert found is not None
        return found

    def events(self, jid: int) -> list[JourneyEvent]:
        return list(
            self.db.scalars(
                select(JourneyEvent).where(JourneyEvent.journey_id == jid).order_by(JourneyEvent.id)
            )
        )

    def notes(self, jid: int) -> list[JourneyNote]:
        return list(
            self.db.scalars(select(JourneyNote).where(JourneyNote.journey_id == jid).order_by(JourneyNote.id))
        )


def _category(db: Session, org: int, name: str, *, active: bool = True) -> TreatmentCategory:
    row = TreatmentCategory(organisation_id=org, name=name, is_active=active)
    db.add(row)
    db.flush()
    return row


def _treatment(
    db: Session,
    org: int,
    name: str,
    category: TreatmentCategory,
    *,
    clinical: bool = True,
    active: bool = True,
) -> ProcedureMaster:
    row = ProcedureMaster(
        organisation_id=org, name=name, treatment_category_id=category.id, clinical_type="cosmetic",
        is_clinical=clinical, is_active=active,
    )  # fmt: skip
    db.add(row)
    db.flush()
    return row


@pytest.fixture
def w(client, db, world) -> World:
    a1, a2 = world.branches
    org = world.organisation.id
    d1 = doctor(db, a1, "Dr Invented Ishani")
    d2 = doctor(db, a1, "Dr Invented Rovan")
    d3 = doctor(db, a2, "Dr Invented Tamsel")
    cat = _category(db, org, "Invented Acne Care")
    cat2 = _category(db, org, "Invented Hair Care")
    cat_off = _category(db, org, "Invented Old Care", active=False)
    users: dict[str, dict[str, str]] = {}
    made = World(
        client=client, db=db, world=world, admin=sign_in(client, world.users["admin"].username),
        a1=a1, a2=a2, d1=d1, d2=d2, d3=d3, cat=cat, cat2=cat2, cat_off=cat_off,
        t1=_treatment(db, org, "Invented Peel Course", cat),
        t1b=_treatment(db, org, "Invented Laser Course", cat),
        t_other=_treatment(db, org, "Invented Scalp Course", cat2),
        t_money=_treatment(db, org, "Invented Kit Charge", cat, clinical=False),
        t_off=_treatment(db, org, "Invented Retired Course", cat, active=False),
        p1=patient(db, a1, "ZJR0001", "Invented Orlena Quist", "+919000072001"),
        p2=patient(db, a1, "ZJR0002", "Invented Second Quist", "+919000072002"),
        users=users, gen=Synthetic(db, seed=99),  # mobiles 9000099nnn: unique within the test
    )  # fmt: skip
    users["doctor"] = made.user(role="doctor", doctor_id=d1.id)
    users["doctor2"] = made.user(role="doctor", doctor_id=d2.id)
    users["unlinked_doctor"] = made.user(role="doctor")
    for role in ("reception", "procedure_staff", "manager"):
        users[role] = made.user(role=role)
    return made


def _journey_routes() -> list[tuple[str, str, APIRoute]]:
    """(method, path under /api/v1, route) for every route of the journeys module."""
    found = []
    for ctx in iter_route_contexts(create_app().routes):
        route = ctx.original_route
        if isinstance(route, APIRoute) and ctx.path.startswith(f"{J}"):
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


def test_the_migration_adds_the_flags_the_four_tables_and_the_journey_key(engine):
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    assert {"treatment_journey", "journey_note", "journey_session", "journey_event"} <= tables
    flags = {c["name"]: c for c in insp.get_columns("appointment_type")}
    for name in ("needs_journey", "counts_as_session"):
        assert flags[name]["nullable"] is False
        assert "false" in str(flags[name]["default"]).lower()
    for table in ("treatment_journey", "journey_note", "journey_session", "journey_event"):
        cols = {c["name"] for c in insp.get_columns(table)}
        assert {
            "id",
            "organisation_id",
            "branch_id",
            "version",
            "is_active",
            "legacy_source",
            "legacy_id",
        } <= cols
        assert f"uq_{table}_legacy" in {ix["name"] for ix in insp.get_indexes(table)}
    fks = {
        (fk["name"], fk["constrained_columns"][0], fk["referred_table"])
        for fk in insp.get_foreign_keys("appointment")
    }
    assert ("fk_appointment_journey_id_treatment_journey", "journey_id", "treatment_journey") in fks
    with engine.connect() as conn:
        index = conn.execute(
            text("SELECT indexdef FROM pg_indexes WHERE indexname = 'ix_appointment_journey_id'")
        ).scalar_one()
        session_index = conn.execute(
            text("SELECT indexdef FROM pg_indexes WHERE indexname = 'ux_journey_session_appointment_id'")
        ).scalar_one()
    assert "journey_id IS NOT NULL" in index
    assert "UNIQUE" in session_index and "appointment_id IS NOT NULL" in session_index


def test_every_new_column_names_its_source_or_is_marked_added():
    shared = {"id", "created_at", "updated_at", "is_active", "version", "created_by", "updated_by",
              "organisation_id", "legacy_source", "legacy_table", "legacy_id"}  # fmt: skip
    from app.models.registry import Base

    empty = [
        f"{t.name}.{c.name}"
        for t in Base.metadata.sorted_tables
        if t.name in {"treatment_journey", "journey_note", "journey_session", "journey_event"}
        for c in t.c
        if c.name not in shared and not c.info.get("source")
    ]
    assert empty == []
    flags = Base.metadata.tables["appointment_type"].c
    assert flags["needs_journey"].info.get("source") and flags["counts_as_session"].info.get("source")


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
        command.downgrade(cfg, "e8a4d2c6f1b3")
        insp = inspect(engine)
        down_tables = set(insp.get_table_names())
        down_fks = {fk["referred_table"] for fk in insp.get_foreign_keys("appointment")}
        down_flags = {c["name"] for c in insp.get_columns("appointment_type")}
    finally:
        command.upgrade(cfg, "head")
    assert not down_tables & {"treatment_journey", "journey_note", "journey_session", "journey_event"}
    assert "treatment_journey" not in down_fks and "appointment" in down_tables
    assert not down_flags & {"needs_journey", "counts_as_session"}
    assert "treatment_journey" in set(inspect(engine).get_table_names())


def _migration_module():
    path = next((BACKEND / "alembic" / "versions").glob("*_f_10_treatment_journeys.py"), None)
    assert path is not None, "the migration f_10_treatment_journeys is missing"
    spec = importlib.util.spec_from_file_location("f_10_treatment_journeys", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_migration_guard_stops_when_appointments_already_name_a_journey():
    module = _migration_module()
    assert module.down_revision == "e8a4d2c6f1b3"

    class Bind:
        def __init__(self, count: int) -> None:
            self.count = count

        def execute(self, *_: Any) -> Any:
            count = self.count

            class Result:
                def scalar_one(self) -> int:
                    return count

            return Result()

    module.check_no_journey_links(Bind(0))  # nothing to stop
    with pytest.raises(RuntimeError, match="journey_id"):
        module.check_no_journey_links(Bind(3))


# --- Permissions, settings and labels (AC3, AC5) ----------------------------------------------


def test_the_eleven_codes_are_declared_with_their_role_defaults():
    for code, roles in CODES.items():
        assert PERMISSIONS[code][0] == "journeys", code
        assert set(DEFAULT_ROLES[code]) == set(roles), code
    assert "journeys.manage" not in PERMISSIONS
    assert {c for c in PERMISSIONS if c.startswith("journeys.")} == set(CODES)
    assert MODULE_TITLES["journeys"] == "Treatment journeys"


def test_every_write_route_declares_its_one_rule_and_there_is_no_delete_route():
    routes = _journey_routes()
    assert not [p for m, p, _ in routes if m == "DELETE"]
    found = {(m, p): _rule(r) for m, p, r in routes}
    for (method, path), permission in WRITE_ROUTES.items():
        assert found.get((method, path)) == ("permission", permission), (
            method,
            path,
            found.get((method, path)),
        )
    assert not [p for m, p, _ in routes if "notes/" in p and m in ("PATCH", "PUT")]


def test_the_three_settings_are_declared():
    from app.modules.settings.catalogue import CATALOGUE

    enabled = CATALOGUE["journeys.enabled"]
    assert (enabled.scope, enabled.type, enabled.default) == ("branch", "bool", True)
    required = CATALOGUE["journeys.require_treatment"]
    assert (required.scope, required.type, required.default) == ("organisation", "bool", True)
    days = CATALOGUE["journeys.max_future_start_days"]
    assert (days.scope, days.type, days.default, days.minimum, days.maximum) == (
        "organisation",
        "int",
        30,
        0,
        365,
    )
    assert "Treatments" in CATALOGUE["patients.page_size"].help


def test_the_activity_history_names_the_journey_tables():
    from app.modules.audit.activity import table_label

    assert table_label("treatment_journey") == "Treatment journey"
    assert table_label("journey_note") == "Journey note"
    assert table_label("journey_session") == "Journey session"
    assert table_label("journey_event") == "Journey history"


def test_the_appointment_type_master_shows_the_two_flags(client, world):
    admin = sign_in(client, world.users["admin"].username)
    entries = {m["key"]: m for m in ok(client.get(f"{API}/admin/masters", headers=admin))}
    fields = {f["name"]: f for f in entries["appointment-types"]["fields"]}
    assert fields["needs_journey"]["type"] == "bool" and fields["counts_as_session"]["type"] == "bool"
    made = ok(client.post(f"{API}/admin/masters/appointment-types", json={"name": "Invented Session Visit"},
                          headers={**admin, **key()}), 201)  # fmt: skip
    assert made["values"]["needs_journey"] is False and made["values"]["counts_as_session"] is False


# --- AC2: Start ----------------------------------------------------------------------------------


def test_a_doctor_starts_a_journey_with_a_started_event(w):
    j = w.started(w.users["doctor"])
    assert (j["status"], j["origin"], j["planned_sessions"]) == ("active", "patient", 6)
    assert (j["patient_id"], j["doctor_id"], j["treatment_id"]) == (w.p1.id, w.d1.id, w.t1.id)
    assert j["branch_id"] == w.a1.id and j["start_date"] == today().isoformat()
    assert j["writable"] is True and j["closed_at"] is None
    row = w.row(j["id"])
    assert row.origin == "patient" and row.status == "active"
    [event] = w.events(j["id"])
    assert (event.kind, event.to_status) == ("started", "active")
    audit = w.db.scalars(
        select(AuditLog).where(AuditLog.table_name == "treatment_journey", AuditLog.record_id == str(j["id"]))
    ).all()
    assert [a.action for a in audit] == ["insert"]


def test_several_active_journeys_of_one_patient_at_once(w):
    first = w.started()
    second = w.started()  # the same treatment: no uniqueness rule (BR-TRT-023)
    third = w.started(treatment_category_id=w.cat2.id, treatment_id=w.t_other.id)
    assert {w.row(j["id"]).status for j in (first, second, third)} == {"active"}
    assert len({first["id"], second["id"], third["id"]}) == 3


def test_a_repeated_start_with_one_key_makes_one_journey(w):
    idem = key()
    first = w.start(idem=idem)
    again = w.start(idem=idem)
    assert first.status_code == again.status_code == 201
    assert again.headers.get("Idempotent-Replay") == "true"
    assert first.json() == again.json()
    count = w.db.scalar(
        select(func.count()).select_from(TreatmentJourney).where(TreatmentJourney.patient_id == w.p1.id)
    )
    assert count == 1


@pytest.mark.parametrize("field", ["patient_id", "treatment_category_id", "doctor_id", "start_date"])
def test_a_missing_required_value_is_named(w, field):
    body = error(w.start(**{field: None}), 422, "required")
    assert body["field"] == field


def test_the_category_must_be_an_active_category_of_the_organisation(w, other_world, db):
    error(w.start(treatment_category_id=w.cat_off.id, treatment_id=None), 422, "invalid_value")
    foreign = _category(db, other_world.organisation.id, "Invented Foreign Care")
    body = error(w.start(treatment_category_id=foreign.id, treatment_id=None), 422, "invalid_value")
    assert body["field"] == "treatment_category_id"


def test_the_treatment_must_be_active_clinical_and_of_the_category(w):
    assert error(w.start(treatment_id=w.t_off.id), 422, "invalid_value")["field"] == "treatment_id"
    assert error(w.start(treatment_id=w.t_money.id), 422, "invalid_value")["field"] == "treatment_id"
    body = error(w.start(treatment_id=w.t_other.id), 422, "treatment_not_in_category")
    assert body["field"] == "treatment_id"


def test_require_treatment_on_refuses_a_start_without_a_treatment(w):
    body = error(w.start(treatment_id=None), 422, "required")
    assert body["field"] == "treatment_id"


def test_require_treatment_off_accepts_the_category_alone_and_still_checks_a_given_treatment(w, set_setting):
    set_setting("journeys.require_treatment", False, organisation_id=w.org)
    j = w.started(treatment_id=None)
    assert j["treatment_id"] is None and j["treatment_category_id"] == w.cat.id
    assert error(w.start(treatment_id=None, treatment_category_id=None), 422, "required")["field"] == (
        "treatment_category_id"
    )
    error(w.start(treatment_id=w.t_other.id), 422, "treatment_not_in_category")


def test_the_doctor_must_work_at_the_branch(w):
    body = error(w.start(doctor_id=w.d3.id), 422, "doctor_not_at_branch")
    assert body["field"] == "doctor_id"


def test_a_user_without_view_all_names_only_their_own_doctor(w):
    body = error(w.start(w.users["doctor"], doctor_id=w.d2.id), 422, "doctor_not_own")
    assert body["field"] == "doctor_id"
    error(w.start(w.users["unlinked_doctor"]), 422, "doctor_not_own")
    assert w.started(w.users["doctor"], doctor_id=w.d1.id)["doctor_id"] == w.d1.id


def test_a_closed_or_inactive_patient_refuses_a_start(w, db):
    close_patient(db, w.p2, w.p1, w.world.users["admin"].id)
    error(w.start(patient_id=w.p2.id), 409, "patient_closed")
    third = patient(db, w.a1, "ZJR0003", "Invented Third Quist", "+919000072003", is_active=False)
    error(w.start(patient_id=third.id), 409, "patient_inactive")


def test_a_patient_of_another_organisation_answers_not_found(w, other_world, db):
    foreign = patient(db, other_world.branches[0], "ZJR0009", "Invented Foreign Quist", "+919000072009")
    error(w.start(patient_id=foreign.id), 404, "not_found")


def test_an_outside_location_cannot_start_a_journey(w, db):
    camp = outside_branch(db, w.world)
    error(w.start({**w.admin, BRANCH_HEADER: str(camp.id)}), 409, "outside_location")


def test_the_start_date_may_be_past_and_up_to_the_setting_ahead(w, set_setting):
    assert w.started(start_date=(today() - timedelta(days=800)).isoformat())["id"]
    assert w.started(start_date=(today() + timedelta(days=30)).isoformat())["id"]
    body = error(w.start(start_date=(today() + timedelta(days=31)).isoformat()), 422, "start_date_too_far")
    assert body["field"] == "start_date" and body["details"]["max_days"] == 30
    set_setting("journeys.max_future_start_days", 0, organisation_id=w.org)
    assert w.started(start_date=today().isoformat())["id"]
    error(w.start(start_date=(today() + timedelta(days=1)).isoformat()), 422, "start_date_too_far")


@pytest.mark.parametrize(("planned", "status"), [(None, 201), (1, 201), (999, 201), (0, 422), (1000, 422)])
def test_planned_sessions_are_empty_or_one_to_999(w, planned, status):
    body = w.body()
    body["planned_sessions"] = planned
    r = w.client.post(J, json=body, headers={**w.admin, **key()})
    assert r.status_code == status, r.text
    if status == 422:
        assert r.json()["error"]["field"] == "planned_sessions"
    else:
        assert r.json()["journey"]["planned_sessions"] == planned


# --- Status moves (PRD req. 2, 3, 3a, 4) --------------------------------------------------------


def test_hold_resume_complete_and_reopen_with_their_events(w):
    j = w.started()
    held = ok(w.act(j["id"], "hold", {"version": j["version"]}))["journey"]
    assert held["status"] == "on_hold"
    resumed = ok(w.act(j["id"], "resume", {"version": held["version"]}))["journey"]
    assert resumed["status"] == "active"
    done = ok(
        w.act(j["id"], "complete", {"notes": "Invented outcome: clear skin", "version": resumed["version"]})
    )
    assert done["journey"]["status"] == "completed" and done["journey"]["closed_at"]
    assert done["scheduled"] == []
    row = w.row(j["id"])
    assert row.closed_at is not None and row.closed_by is not None
    reopened = ok(
        w.act(j["id"], "reopen", {"reason": "Invented relapse", "version": done["journey"]["version"]})
    )
    assert reopened["journey"]["status"] == "active" and reopened["journey"]["closed_at"] is None
    row = w.row(j["id"])
    assert (row.start_date, row.planned_sessions, row.closed_by) == (today(), 6, None)
    events = w.events(j["id"])
    assert [(e.kind, e.from_status, e.to_status) for e in events] == [
        ("started", None, "active"),
        ("held", "active", "on_hold"),
        ("resumed", "on_hold", "active"),
        ("completed", "active", "completed"),
        ("reopened", "completed", "active"),
    ]
    notes = w.notes(j["id"])
    assert [n.kind for n in notes] == ["outcome", "reopen"]  # the earlier outcome note stays
    assert events[3].note_id == notes[0].id and events[4].note_id == notes[1].id
    assert "notes" not in done["journey"] and SECRET_NOTE not in str(done)


def test_discontinue_from_on_hold_and_reopen(w):
    j = w.started()
    held = ok(w.act(j["id"], "hold", {"version": j["version"]}))["journey"]
    gone = ok(w.act(j["id"], "discontinue", {"notes": "Invented: moved away", "version": held["version"]}))
    assert gone["journey"]["status"] == "discontinued"
    back = ok(w.act(j["id"], "reopen", {"reason": "Invented return", "version": gone["journey"]["version"]}))
    assert back["journey"]["status"] == "active"
    assert [e.kind for e in w.events(j["id"])] == ["started", "held", "discontinued", "reopened"]


@pytest.mark.parametrize("action", ["complete", "discontinue"])
@pytest.mark.parametrize("notes", [None, "", "   "])
def test_a_close_without_outcome_notes_is_refused_naming_notes(w, action, notes):
    j = w.started()
    body: dict[str, Any] = {"version": j["version"]}
    if notes is not None:
        body["notes"] = notes
    assert error(w.act(j["id"], action, body), 422, "required")["field"] == "notes"
    assert w.row(j["id"]).status == "active"


def test_a_reopen_without_a_reason_is_refused_naming_reason(w):
    j = w.started()
    done = ok(w.act(j["id"], "complete", {"notes": "Invented outcome", "version": j["version"]}))["journey"]
    assert error(w.act(j["id"], "reopen", {"version": done["version"]}), 422, "required")["field"] == "reason"
    assert (
        error(w.act(j["id"], "reopen", {"reason": "  ", "version": done["version"]}), 422, "required")[
            "field"
        ]
        == "reason"
    )
    assert w.row(j["id"]).status == "completed"


def test_a_move_not_allowed_names_the_current_status(w):
    j = w.started()
    body = error(w.act(j["id"], "resume", {"version": j["version"]}), 409, "journey_move_not_allowed")
    assert body["details"]["status"] == "active"
    error(
        w.act(j["id"], "reopen", {"reason": "Invented", "version": j["version"]}),
        409,
        "journey_move_not_allowed",
    )
    done = ok(w.act(j["id"], "complete", {"notes": "Invented outcome", "version": j["version"]}))["journey"]
    for action, extra in (
        ("hold", {}),
        ("resume", {}),
        ("complete", {"notes": "x"}),
        ("discontinue", {"notes": "x"}),
    ):
        body = error(
            w.act(j["id"], action, {"version": done["version"], **extra}), 409, "journey_move_not_allowed"
        )
        assert body["details"]["status"] == "completed"


def test_an_outdated_copy_answers_409_and_a_missing_version_422(w):
    j = w.started()
    ok(w.act(j["id"], "hold", {"version": j["version"]}))
    error(w.act(j["id"], "resume", {"version": j["version"]}), 409, "stale_record")
    error(w.act(j["id"], "resume", {}), 422, "version_required")


def _linked(w: World, jid: int, day: date, at: time, *, status: str = "scheduled") -> Appointment:
    starts = appointment_rules.moment(day, at, ZONE)
    row = Appointment(
        organisation_id=w.org, branch_id=w.a1.id, patient_id=w.p1.id, doctor_id=w.d1.id,
        appointment_type_id=consultation_id(w.db, w.org), local_date=day, starts_at=starts,
        ends_at=starts + timedelta(minutes=15), status=status, source="phone", journey_id=jid,
    )  # fmt: skip
    w.db.add(row)
    w.db.flush()
    return row


def test_closing_lists_the_scheduled_linked_appointments_and_moves_none(w):
    j = w.started()
    other = w.started()
    ahead = today() + timedelta(days=5)
    coming = _linked(w, j["id"], ahead, time(10))
    _linked(w, j["id"], ahead, time(11), status="cancelled")
    _linked(w, j["id"], today() - timedelta(days=3), time(10))  # its slot has ended
    _linked(w, other["id"], ahead, time(12))  # another journey's
    done = ok(w.act(j["id"], "complete", {"notes": "Invented outcome", "version": j["version"]}))
    assert [s["id"] for s in done["scheduled"]] == [coming.id]
    item = done["scheduled"][0]
    assert item["date"] == ahead.isoformat() and item["time"] == "10:00"
    assert item["doctor_id"] == w.d1.id and item["doctor"] == w.d1.name and item["type"]
    w.db.expire_all()
    assert w.db.get(Appointment, coming.id).status == "scheduled"


# --- Edit (PRD req. 20) --------------------------------------------------------------------------


def test_an_edit_changes_doctor_date_and_plan_and_records_the_field_names(w):
    j = w.started(start_date=(today() - timedelta(days=10)).isoformat())
    new_date = (today() - timedelta(days=2)).isoformat()
    edited = ok(w.patch(j["id"], {"doctor_id": w.d2.id, "start_date": new_date, "planned_sessions": 8,
                                  "version": j["version"]}))["journey"]  # fmt: skip
    assert (edited["doctor_id"], edited["start_date"], edited["planned_sessions"]) == (w.d2.id, new_date, 8)
    assert edited["version"] > j["version"]
    event = w.events(j["id"])[-1]
    assert event.kind == "edited"
    assert set((event.fields or "").split(",")) == {"doctor_id", "start_date", "planned_sessions"}
    assert w.d2.name not in (event.fields or "") and new_date not in (event.fields or "")
    cleared = ok(w.patch(j["id"], {"planned_sessions": None, "version": edited["version"]}))["journey"]
    assert cleared["planned_sessions"] is None


def test_an_edit_cannot_change_the_category_or_an_existing_treatment(w):
    j = w.started()
    error(
        w.patch(j["id"], {"treatment_category_id": w.cat2.id, "version": j["version"]}),
        422,
        "validation_error",
    )
    body = error(w.patch(j["id"], {"treatment_id": w.t1b.id, "version": j["version"]}), 422,
                 "treatment_change_not_allowed")  # fmt: skip
    assert body["field"] == "treatment_id"
    same = ok(w.patch(j["id"], {"treatment_id": w.t1.id, "version": j["version"]}))["journey"]
    assert same["treatment_id"] == w.t1.id and same["treatment_category_id"] == w.cat.id


def test_an_edit_fills_an_empty_treatment_and_is_required_to_while_the_setting_is_on(w, set_setting):
    setting = set_setting("journeys.require_treatment", False, organisation_id=w.org)
    j = w.started(treatment_id=None)
    setting.value = True
    w.db.flush()
    body = error(w.patch(j["id"], {"planned_sessions": 4, "version": j["version"]}), 422, "required")
    assert body["field"] == "treatment_id"
    error(
        w.patch(j["id"], {"treatment_id": w.t_other.id, "version": j["version"]}),
        422,
        "treatment_not_in_category",
    )
    error(w.patch(j["id"], {"treatment_id": w.t_money.id, "version": j["version"]}), 422, "invalid_value")
    filled = ok(w.patch(j["id"], {"treatment_id": w.t1b.id, "version": j["version"]}))["journey"]
    assert filled["treatment_id"] == w.t1b.id
    assert "treatment_id" in (w.events(j["id"])[-1].fields or "")


def test_an_edit_applies_the_start_rules_to_the_changed_fields(w):
    j = w.started(w.users["doctor"])
    error(
        w.patch(j["id"], {"doctor_id": w.d2.id, "version": j["version"]}, w.users["doctor"]),
        422,
        "doctor_not_own",
    )
    error(w.patch(j["id"], {"doctor_id": w.d3.id, "version": j["version"]}), 422, "doctor_not_at_branch")
    too_far = (today() + timedelta(days=31)).isoformat()
    error(w.patch(j["id"], {"start_date": too_far, "version": j["version"]}), 422, "start_date_too_far")
    error(w.patch(j["id"], {"planned_sessions": 0, "version": j["version"]}), 422, "invalid_value")
    error(w.patch(j["id"], {"start_date": None, "version": j["version"]}), 422, "required")


def test_an_edit_of_a_closed_journey_or_from_an_outdated_copy_is_refused(w):
    j = w.started()
    ok(w.patch(j["id"], {"planned_sessions": 7, "version": j["version"]}))
    error(w.patch(j["id"], {"planned_sessions": 9, "version": j["version"]}), 409, "stale_record")
    current = w.row(j["id"]).version
    done = ok(w.act(j["id"], "complete", {"notes": "Invented outcome", "version": current}))["journey"]
    body = error(
        w.patch(j["id"], {"planned_sessions": 9, "version": done["version"]}), 409, "journey_move_not_allowed"
    )
    assert body["details"]["status"] == "completed"


def test_an_edit_that_changes_no_field_writes_no_event_and_keeps_the_version(w):
    """Review #67 F4: a PATCH with only the version, or with the current values, answers the journey
    unchanged: no ``edited`` event, no new version; an outdated version is still refused."""
    j = w.started()
    before = [e.id for e in w.events(j["id"])]
    for body in ({}, {"doctor_id": j["doctor_id"], "planned_sessions": j["planned_sessions"],
                      "start_date": j["start_date"], "treatment_id": j["treatment_id"]}):  # fmt: skip
        same = ok(w.patch(j["id"], {**body, "version": j["version"]}))["journey"]
        assert same["version"] == j["version"] and w.row(j["id"]).version == j["version"]
        assert [e.id for e in w.events(j["id"])] == before
    ok(w.patch(j["id"], {"planned_sessions": 7, "version": j["version"]}))
    error(w.patch(j["id"], {"version": j["version"]}), 409, "stale_record")


# --- Notes (PRD req. 5) --------------------------------------------------------------------------


def test_a_note_is_added_with_an_event_and_its_text_is_masked_in_the_audit_row(w):
    j = w.started()
    made = ok(w.client.post(f"{J}/{j['id']}/notes", json={"text": SECRET_NOTE + "\nsecond line"},
                            headers={**w.users["procedure_staff"], **key()}), 201)  # fmt: skip
    assert SECRET_NOTE not in str(made)
    [note] = w.notes(j["id"])
    assert (note.kind, note.text) == ("note", SECRET_NOTE + "\nsecond line")
    assert w.events(j["id"])[-1].kind == "note_added" and w.events(j["id"])[-1].note_id == note.id
    audit = w.db.scalars(select(AuditLog).where(AuditLog.table_name == "journey_note")).all()
    assert audit and all(a.after.get("text") == MASK for a in audit if a.after)
    everything = " ".join(str((a.before, a.after)) for a in w.db.scalars(select(AuditLog)))
    assert "Zorvellian" not in everything


def test_outcome_and_reopen_text_is_masked_in_the_audit_row(w):
    j = w.started()
    done = ok(w.act(j["id"], "complete", {"notes": SECRET_NOTE, "version": j["version"]}))["journey"]
    ok(w.act(j["id"], "reopen", {"reason": SECRET_NOTE, "version": done["version"]}))
    everything = " ".join(str((a.before, a.after)) for a in w.db.scalars(select(AuditLog)))
    assert "Zorvellian" not in everything


def test_a_note_needs_text_and_an_open_journey(w):
    j = w.started()
    post = lambda body: w.client.post(f"{J}/{j['id']}/notes", json=body, headers={**w.admin, **key()})  # noqa: E731
    assert error(post({"text": "  "}), 422, "required")["field"] == "text"
    assert error(post({}), 422, "required")["field"] == "text"
    assert error(post({"text": "bad\x00text"}), 422, "validation_error")["field"] == "text"
    ok(w.act(j["id"], "complete", {"notes": "Invented outcome", "version": j["version"]}))
    body = error(post({"text": "Invented late note"}), 409, "journey_move_not_allowed")
    assert body["details"]["status"] == "completed"
    assert [n.kind for n in w.notes(j["id"])] == ["outcome"]


# --- AC3: rights ---------------------------------------------------------------------------------


def test_admin_and_doctor_start_complete_discontinue_and_reopen_by_default(w):
    for who in ("admin", "doctor"):
        headers = w.admin if who == "admin" else w.users["doctor"]
        for action in ("complete", "discontinue"):
            j = w.started(headers)
            done = ok(w.act(j["id"], action, {"notes": "Invented outcome", "version": j["version"]}, headers))
            ok(
                w.act(
                    j["id"], "reopen", {"reason": "Invented", "version": done["journey"]["version"]}, headers
                )
            )


@pytest.mark.parametrize("role", ["reception", "procedure_staff", "manager"])
def test_reception_procedure_staff_and_manager_cannot_start_edit_close_or_reopen(w, role):
    headers = w.users[role]
    j = w.started()
    error(w.start(headers), 403, "forbidden")
    error(w.patch(j["id"], {"planned_sessions": 3, "version": j["version"]}, headers), 403, "forbidden")
    for action, body in (("hold", {}), ("complete", {"notes": "x"}), ("discontinue", {"notes": "x"})):
        error(w.act(j["id"], action, {"version": j["version"], **body}, headers), 403, "forbidden")
    done = ok(w.act(j["id"], "complete", {"notes": "Invented outcome", "version": j["version"]}))["journey"]
    error(w.act(j["id"], "reopen", {"reason": "x", "version": done["version"]}, headers), 403, "forbidden")
    assert w.row(j["id"]).status == "completed"


def test_procedure_staff_add_notes_and_reception_cannot(w):
    j = w.started()
    post = lambda h: w.client.post(f"{J}/{j['id']}/notes", json={"text": "Invented"}, headers={**h, **key()})  # noqa: E731
    ok(post(w.users["procedure_staff"]), 201)
    error(post(w.users["reception"]), 403, "forbidden")
    error(post(w.users["manager"]), 403, "forbidden")


def test_a_role_with_close_alone_completes_but_cannot_discontinue(w, db):
    headers = w.user(permissions=["journeys.view", "journeys.view_all", "journeys.close"])
    j = w.started()
    error(w.act(j["id"], "discontinue", {"notes": "x", "version": j["version"]}, headers), 403, "forbidden")
    ok(w.act(j["id"], "complete", {"notes": "Invented outcome", "version": j["version"]}, headers))


def test_each_write_route_is_refused_without_its_code(w, db):
    everything_but = {code: [c for c in CODES if c != code] for code in set(WRITE_ROUTES.values())}
    j = w.started()
    done = w.started()
    closed = ok(w.act(done["id"], "complete", {"notes": "Invented outcome", "version": done["version"]}))[
        "journey"
    ]
    for code, codes in everything_but.items():
        headers = w.user(permissions=codes)
        for (method, path), permission in WRITE_ROUTES.items():
            if permission != code:
                continue
            target = closed if path.endswith("/reopen") else j
            url = API + path.replace("{journey_id}", str(target["id"]))
            body = w.body() if path == "/journeys" else {"version": target["version"]}
            if "/sessions" in path:
                url, body = _session_call(w, path, target)
            r = w.client.request(method, url, json=body, headers={**headers, **key()})
            assert r.status_code == 403, (code, method, path, r.text)


def _session_call(w: World, path: str, target: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """(url, body) of a session route of journey ``target`` (F-10-T3), on a completed session
    recorded on it directly."""
    if "{session_id}" not in path:
        return API + path.replace("{journey_id}", str(target["id"])), {"session_date": today().isoformat()}
    row = JourneySession(
        organisation_id=w.org, branch_id=target["branch_id"], journey_id=target["id"], session_date=today(),
        status="completed", source="manual", completed_at=datetime.now(UTC),
    )  # fmt: skip
    w.db.add(row)
    w.db.flush()
    url = API + path.replace("{journey_id}", str(target["id"])).replace("{session_id}", str(row.id))
    body: dict[str, Any] = {"version": row.version}
    if path.endswith("/undo"):
        body["reason"] = "Invented reason"
    return url, body


def _write_calls(
    w: World, j: dict[str, Any], closed: dict[str, Any]
) -> list[tuple[str, str, dict[str, Any]]]:
    """(method, url, body) for every write route of the module on journey ``j`` (reopen on ``closed``)."""
    calls = []
    for method, path, _ in _journey_routes():
        if method == "GET" or (method, path) in READ_POSTS:
            continue
        if path == "/journeys":
            calls.append((method, J, w.body()))
            continue
        if "/sessions" in path:
            calls.append((method, *_session_call(w, path, j)))
            continue
        target = closed if path.endswith("/reopen") else j
        url = API + path.replace("{journey_id}", str(target["id"]))
        body: dict[str, Any] = {"version": target["version"]}
        if path.endswith(("/complete", "/discontinue")):
            body["notes"] = "Invented outcome"
        elif path.endswith("/reopen"):
            body["reason"] = "Invented reason"
        elif path.endswith("/notes"):
            body = {"text": "Invented note"}
        elif method == "PATCH":
            body["planned_sessions"] = 5
        calls.append((method, url, body))
    return calls


def test_a_doctor_without_view_all_gets_not_found_on_another_doctors_journey(w):
    theirs = w.started(doctor_id=w.d2.id)
    closed_theirs = w.started(doctor_id=w.d2.id)
    closed_theirs = ok(
        w.act(closed_theirs["id"], "complete", {"notes": "x", "version": closed_theirs["version"]})
    )["journey"]
    calls = [c for c in _write_calls(w, theirs, closed_theirs) if c[1] != J]
    assert len(calls) >= 10
    for method, url, body in calls:
        r = w.client.request(method, url, json=body, headers={**w.users["doctor"], **key()})
        assert r.status_code == 404, (method, url, r.text)
        assert r.json()["error"]["code"] == "not_found"
    for method, path, _ in _journey_routes():
        if method == "GET" and "{journey_id}" in path:
            r = w.client.get(API + path.replace("{journey_id}", str(theirs["id"])), headers=w.users["doctor"])
            assert r.status_code == 404, (path, r.text)
    # The doctor's own journey answers; the same doctor's write works.
    mine = w.started(doctor_id=w.d1.id)
    ok(w.act(mine["id"], "hold", {"version": mine["version"]}, w.users["doctor"]))


def test_another_branch_or_organisation_journey_answers_not_found(w, db, other_world):
    a2_journey = w.started({**w.admin, BRANCH_HEADER: str(w.a2.id)}, doctor_id=w.d3.id)
    # A user who sees every journey and may edit, but holds A1 only.
    a1_only = w.user(permissions=["journeys.view", "journeys.view_all", "journeys.edit"])
    error(w.act(a2_journey["id"], "hold", {"version": a2_journey["version"]}, a1_only), 404, "not_found")
    error(w.patch(a2_journey["id"], {"planned_sessions": 2, "version": a2_journey["version"]}, a1_only),
          404, "not_found")  # fmt: skip
    foreign_admin = sign_in(w.client, other_world.users["admin"].username)
    error(
        w.act(a2_journey["id"], "hold", {"version": a2_journey["version"]}, foreign_admin), 404, "not_found"
    )
    error(w.patch(a2_journey["id"], {"planned_sessions": 2, "version": a2_journey["version"]}, foreign_admin),
          404, "not_found")  # fmt: skip


# --- AC4: the switch -----------------------------------------------------------------------------


def test_with_the_switch_off_at_a_branch_every_write_there_answers_journeys_disabled(w, set_setting):
    j = w.started()
    done = w.started()
    closed = ok(w.act(done["id"], "complete", {"notes": "Invented outcome", "version": done["version"]}))[
        "journey"
    ]
    before = (w.db.scalar(select(func.count()).select_from(TreatmentJourney)),
              w.db.scalar(select(func.count()).select_from(JourneyNote)))  # fmt: skip
    set_setting("journeys.enabled", False, organisation_id=w.org, branch_id=w.a1.id)
    calls = _write_calls(w, j, closed)
    assert len(calls) >= 11
    for method, url, body in calls:
        r = w.client.request(method, url, json=body, headers={**w.admin, **key()})
        assert r.status_code == 409, (method, url, r.text)
        assert r.json()["error"]["code"] == "journeys_disabled", (method, url, r.text)
    for method, path, _ in _journey_routes():
        if method == "GET":
            r = w.client.get(read_url(path, j), headers=w.admin)
            assert r.status_code == 200, (path, r.text)
    after = (w.db.scalar(select(func.count()).select_from(TreatmentJourney)),
             w.db.scalar(select(func.count()).select_from(JourneyNote)))  # fmt: skip
    assert after == before  # nothing deleted, nothing written
    assert w.row(j["id"]).status == "active" and w.row(closed["id"]).status == "completed"
    # Another branch with the switch on is unaffected.
    a2 = {**w.admin, BRANCH_HEADER: str(w.a2.id)}
    other = w.started(a2, doctor_id=w.d3.id)
    ok(w.act(other["id"], "hold", {"version": other["version"]}, a2))


def test_the_organisation_value_applies_to_a_branch_without_an_override(w, set_setting):
    a2 = {**w.admin, BRANCH_HEADER: str(w.a2.id)}
    j = w.started(a2, doctor_id=w.d3.id)
    set_setting("journeys.enabled", False, organisation_id=w.org)
    error(w.start(a2, doctor_id=w.d3.id), 409, "journeys_disabled")
    error(w.act(j["id"], "hold", {"version": j["version"]}, a2), 409, "journeys_disabled")
    error(w.start(), 409, "journeys_disabled")
    set_setting("journeys.enabled", True, organisation_id=w.org, branch_id=w.a2.id)
    ok(w.act(j["id"], "hold", {"version": j["version"]}, a2))
    error(w.start(), 409, "journeys_disabled")  # A1 still follows the organisation value


# --- AC4: two simultaneous status changes --------------------------------------------------------

WAIT_SECONDS = 5.0
JOIN_SECONDS = 15.0


@contextmanager
def _own_session(engine) -> Iterator[Session]:
    conn: Connection = engine.connect()
    conn.execute(text("SET lock_timeout = '10s'"))
    conn.commit()
    session = Session(bind=conn, expire_on_commit=False)
    session.info["audit_disabled"] = True
    try:
        yield session
    finally:
        session.rollback()
        session.close()
        conn.rollback()
        conn.execute(text("RESET lock_timeout"))
        conn.commit()
        conn.close()


@dataclass
class Committed:
    actor: Actor
    journey_id: int
    version: int


@contextmanager
def _committed_journey(engine) -> Iterator[Committed]:
    """An invented organisation, clinic branch, doctor, category, treatment, patient and one Active
    journey, committed; everything is removed afterwards."""
    from app.modules.journeys.models import JourneySession

    with _own_session(engine) as setup:
        org_id: int | None = None
        try:
            code = "JR" + uuid.uuid4().hex[:6].upper()
            org = Organisation(code=code, name="Invented Journey Race Clinic")
            setup.add(org)
            setup.flush()
            org_id = org.id
            branch = Branch(
                organisation_id=org.id, code=code + "1", name="Invented Race Branch", kind="clinic"
            )
            setup.add(branch)
            setup.flush()
            race_doctor = Doctor(organisation_id=org.id, name="Dr Invented Race")
            category = TreatmentCategory(organisation_id=org.id, name="Invented Race Care")
            setup.add_all([race_doctor, category])
            setup.flush()
            setup.add(DoctorBranch(organisation_id=org.id, branch_id=branch.id, doctor_id=race_doctor.id))
            person = Patient(organisation_id=org.id, branch_id=branch.id, patient_number=f"{code}P",
                             full_name="Invented Race Person", mobile="+919000073001")  # fmt: skip
            setup.add(person)
            setup.flush()
            journey = TreatmentJourney(
                organisation_id=org.id, branch_id=branch.id, patient_id=person.id,
                treatment_category_id=category.id, doctor_id=race_doctor.id, start_date=today(),
                status="active", origin="patient",
            )  # fmt: skip
            setup.add(journey)
            setup.flush()
            actor = Actor(
                user_id=None, organisation_id=org.id, branch_ids=frozenset({branch.id}), all_branches=False,
                active_branch_id=branch.id, permissions=frozenset(PERMISSIONS),
            )  # fmt: skip
            setup.commit()
            yield Committed(actor, journey.id, journey.version)
        finally:
            setup.rollback()
            if org_id is not None:
                for model in (JourneyEvent, JourneySession, JourneyNote):
                    setup.execute(delete(model).where(model.organisation_id == org_id))
                for model in (TreatmentJourney, Patient, DoctorBranch, Doctor, TreatmentCategory,
                              SettingValue, AppUser, AppointmentType, Branch):  # fmt: skip
                    setup.execute(delete(model).where(model.organisation_id == org_id))
                setup.execute(delete(Organisation).where(Organisation.id == org_id))
            setup.commit()


def _outcome(action: Callable[[], Any]) -> str:
    try:
        action()
        return "ok"
    except Exception as exc:  # the outcome is what the test compares
        return exc.code if isinstance(exc, AppError) else type(getattr(exc, "orig", None) or exc).__name__


def test_two_simultaneous_status_changes_give_one_result_and_one_conflict(engine):
    from app.modules.journeys import service
    from app.modules.journeys.schemas import CloseIn

    with _committed_journey(engine) as c, _own_session(engine) as one, _own_session(engine) as two:
        one.info["actor"] = two.info["actor"] = c.actor
        close = CloseIn(notes="Invented outcome", version=c.version)
        first = _outcome(lambda: service.change_status(one, c.actor, c.journey_id, "complete", close))
        result: dict[str, str] = {}
        pid: list[int] = []
        ready = threading.Event()

        def run() -> None:
            pid.append(int(two.scalar(text("SELECT pg_backend_pid()")) or 0))
            ready.set()
            other = CloseIn(notes="Invented other", version=c.version)
            outcome = _outcome(
                lambda: service.change_status(two, c.actor, c.journey_id, "discontinue", other)
            )
            if outcome == "ok":
                outcome = _outcome(two.commit)
            else:
                two.rollback()
            result["outcome"] = outcome

        worker = threading.Thread(target=run, daemon=True)
        worker.start()
        waited = False
        try:
            if ready.wait(WAIT_SECONDS):
                deadline = clock.monotonic() + WAIT_SECONDS
                with engine.connect() as watcher:
                    while clock.monotonic() < deadline and worker.is_alive():
                        kind = watcher.execute(
                            text("SELECT wait_event_type FROM pg_stat_activity WHERE pid = :pid"),
                            {"pid": pid[0]},
                        ).scalar()
                        watcher.rollback()
                        if kind == "Lock":
                            waited = True
                            break
                        clock.sleep(0.02)
            if first == "ok":
                one.commit()
        finally:
            one.rollback()
            worker.join(JOIN_SECONDS)
        assert not worker.is_alive(), "the second change never finished"
        assert first == "ok"
        assert waited, "the second change did not wait for the first one's row lock"
        assert result["outcome"] == "stale_record"
        with _own_session(engine) as check:
            row = check.get(TreatmentJourney, c.journey_id)
            assert row is not None and row.status == "completed"
            kinds = check.scalars(
                select(JourneyEvent.kind).where(JourneyEvent.journey_id == c.journey_id)
            ).all()
            assert list(kinds) == ["completed"]


# --- Invented data (seed-synthetic) --------------------------------------------------------------


def test_seed_synthetic_adds_invented_journeys_and_two_flagged_types(db, world):
    gen = Synthetic(db, seed=5)
    gen.masters(world)
    gen.patients(world, count=4)
    made = gen.journeys(world)
    assert made["journeys"] and {j.status for j in made["journeys"]} >= {"active"}
    flagged = db.scalars(
        select(AppointmentType).where(
            AppointmentType.organisation_id == world.organisation.id,
            (AppointmentType.needs_journey.is_(True)) | (AppointmentType.counts_as_session.is_(True)),
        )
    ).all()
    assert (
        {t.name for t in flagged}
        and any(t.needs_journey for t in flagged)
        and any(t.counts_as_session for t in flagged)
    )
    for j in made["journeys"]:
        assert db.scalars(select(JourneyEvent).where(JourneyEvent.journey_id == j.id)).first() is not None
