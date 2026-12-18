"""Isolation of the appointments module, route by route (F-08-T3; task #58 AC4; Master PRD F-08-T06;
PRD #55 req. 21; tech spec #55 §Contracts routes "each has an organisation and a branch isolation
case", §Security "Isolation"; inv#2, inv#3).

The routes are read from the application's route table: every route of the appointments router, as
mounted in the application, must have a case in ``CASES``, so a new route without one fails
``test_every_appointments_route_has_an_isolation_case``. Each case runs twice: as the administrator of
another organisation, and as an administrator of this organisation limited to its other branch. Both
hold every permission, so only scoping keeps them out: another organisation's or branch's appointment,
holiday and leave answer 404 (never 403) and appear in no list. A doctor without
``appointments.view_all`` sees only their own column and gets 404 for another doctor's appointment.
Without the permission every route answers 403.

Every name, number and mobile is invented (inv#8).
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta
from typing import Any

import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.devdata.synthetic import Synthetic, SyntheticWorld
from app.main import create_app
from app.modules.appointments.models import Appointment, AppointmentStatusEvent, DoctorLeave, Holiday
from app.modules.masters.models.doctors import Doctor
from app.modules.org.models import Branch
from app.modules.patients.models import Patient, Visit
from tests.appointments_support import (
    MON,
    TUE,
    appointment,
    doctor,
    key,
    patient,
    today,
    user_with,
)
from tests.conftest import PASSWORD, sign_in

API = "/api/v1"
A = f"{API}/appointments"
SECRET_NAME = "Quessaly Thornwick"  # stored only on this organisation's first branch
SECRET_NUMBER = "ZQA0001"
YESTERDAY = today() - timedelta(days=1)


@dataclass
class Ours:
    """This organisation's records on its first branch."""

    branch: Branch
    doctor: Doctor
    patient: Patient
    booked: Appointment  # Monday 09:00, Scheduled, on the holiday
    gone: Appointment  # yesterday 09:00, Scheduled: Missed on read
    stored_missed: Appointment  # yesterday 09:15, stored Missed
    came: Appointment  # today, Arrived with its visit
    holiday: Holiday
    leave: DoctorLeave

    @property
    def appointments(self) -> list[Appointment]:
        return [self.booked, self.gone, self.stored_missed, self.came]


@dataclass
class Scene:
    client: TestClient
    db: Session
    headers: dict[str, str]
    ours: Ours
    own_branch: Branch
    own_doctor: Doctor  # works every day 09:00 to 11:00 at the intruder's branch
    own_patient: Patient
    before: dict[str, Any] = field(default_factory=dict)

    def snapshot(self) -> dict[str, Any]:
        o = self.ours
        rows = [*o.appointments, o.holiday, o.leave]
        for row in rows:
            self.db.refresh(row)
        return {
            "rows": [(type(r).__name__, r.id, r.version, getattr(r, "status", None)) for r in rows],
            "events": self.db.scalar(
                select(func.count())
                .select_from(AppointmentStatusEvent)
                .where(AppointmentStatusEvent.appointment_id.in_([a.id for a in o.appointments]))
            ),
            "rebooked": self.db.scalar(
                select(func.count())
                .select_from(Appointment)
                .where(Appointment.rebooked_from_id.in_([a.id for a in o.appointments]))
            ),
        }

    def get(self, path: str, **params: Any) -> Any:
        return self.client.get(f"{A}{path}", params=params, headers=self.headers)

    def post(self, path: str, body: dict[str, Any]) -> Any:
        return self.client.post(f"{A}{path}", json=body, headers={**self.headers, **key()})

    def patch(self, path: str, body: dict[str, Any]) -> Any:
        return self.client.patch(f"{A}{path}", json=body, headers=self.headers)


def _clean(r: Any) -> None:
    assert SECRET_NAME not in r.text and SECRET_NUMBER not in r.text, r.text


def _gone(r: Any) -> None:
    assert r.status_code == 404, r.text
    _clean(r)


def _listed(r: Any) -> set[int]:
    assert r.status_code == 200, r.text
    _clean(r)
    return {i["id"] for i in r.json()["items"]}


def _ours(db: Session, world: SyntheticWorld) -> Ours:
    a1 = world.branches[0]
    d = doctor(db, a1, "Dr Invented Isolation")
    p = patient(db, a1, SECRET_NUMBER, SECRET_NAME, "+919000073001")
    came = appointment(db, p, d, today(), time(0), status="arrived")
    visit = Visit(
        organisation_id=a1.organisation_id, branch_id=a1.id, patient_id=p.id, visit_number="ZQA-V1",
        visited_at=datetime.now(UTC), doctor_id=d.id,
    )  # fmt: skip
    db.add(visit)
    db.flush()
    came.visit_id, came.arrived_at = visit.id, datetime.now(UTC)
    holiday = Holiday(
        organisation_id=a1.organisation_id, branch_id=a1.id, holiday_date=MON, name="Invented Day"
    )
    leave = DoctorLeave(
        organisation_id=a1.organisation_id, branch_id=a1.id, doctor_id=d.id, date_from=TUE, date_to=TUE
    )
    db.add_all([holiday, leave])
    db.flush()
    return Ours(
        branch=a1, doctor=d, patient=p,
        booked=appointment(db, p, d, MON, time(9)),
        gone=appointment(db, p, d, YESTERDAY, time(9)),
        stored_missed=appointment(db, p, d, YESTERDAY, time(9, 15), status="missed"),
        came=came, holiday=holiday, leave=leave,
    )  # fmt: skip


def _scene(client: TestClient, db: Session, ours: Ours, user_name: str, branch: Branch, tag: str) -> Scene:
    scene = Scene(
        client=client,
        db=db,
        headers=sign_in(client, user_name),
        ours=ours,
        own_branch=branch,
        own_doctor=doctor(db, branch, f"Dr Invented Intruder {tag}"),
        own_patient=patient(
            db, branch, f"ZQX{tag}01", f"Invented Intruder Person {tag}", f"+9190000740{tag}"
        ),
    )
    scene.before = scene.snapshot()
    return scene


def _org_scene(client: TestClient, db: Session, world: SyntheticWorld, other_world: SyntheticWorld) -> Scene:
    ours = _ours(db, world)
    return _scene(client, db, ours, other_world.users["admin"].username, other_world.branches[0], "11")


def _branch_scene(client: TestClient, db: Session, world: SyntheticWorld) -> Scene:
    ours = _ours(db, world)
    a2 = world.branches[1]
    intruder = Synthetic(db, seed=581).user(
        world.organisation, "orga.admin.elsewhere", PASSWORD, roles=[world.roles["admin"]], branches=[a2]
    )
    return _scene(client, db, ours, intruder.username, a2, "22")


# --- One case per route ----------------------------------------------------------------------------


def _ids(s: Scene) -> set[int]:
    return {a.id for a in s.ours.appointments}


def _day(s: Scene) -> None:
    for day in (MON, YESTERDAY, today()):
        r = s.get("/day", date=day.isoformat())
        assert r.status_code == 200, r.text
        _clean(r)
        body = r.json()
        shown = {a["id"] for a in body["appointments"] + body["cancelled"]}
        assert not shown & _ids(s)
        assert s.ours.doctor.id not in {c["doctor_id"] for c in body["columns"]}
        assert body["holiday"] is None


def _options(s: Scene) -> None:
    r = s.get("/options")
    assert r.status_code == 200, r.text
    _clean(r)
    body = r.json()
    assert s.ours.branch.id not in {b["id"] for b in body["branches"]}
    assert s.ours.doctor.id not in {d["id"] for b in body["branches"] for d in b["doctors"]}


def _slots(s: Scene) -> None:
    _gone(s.get("/slots", doctor_id=s.ours.doctor.id, date=MON.isoformat()))
    _gone(s.get("/slots", doctor_id=s.own_doctor.id, date=MON.isoformat(), branch_id=s.ours.branch.id))


def _attention(s: Scene) -> None:
    assert not _listed(s.get("/attention")) & _ids(s)


def _holidays(s: Scene) -> None:
    assert s.ours.holiday.id not in _listed(s.get("/holidays"))


def _add_holiday(s: Scene) -> None:
    r = s.post("/holidays", {"holiday_date": MON.isoformat(), "name": "Invented Own Day"})
    assert r.status_code == 201, r.text
    _clean(r)
    assert r.json()["holiday"]["branch_id"] == s.own_branch.id
    assert not {c["id"] for c in r.json()["clashes"]} & _ids(s)


def _edit_holiday(s: Scene) -> None:
    _gone(s.patch(f"/holidays/{s.ours.holiday.id}", {"name": "Invented X", "version": 1}))


def _deactivate_holiday(s: Scene) -> None:
    _gone(s.post(f"/holidays/{s.ours.holiday.id}/deactivate", {"version": 1}))


def _reactivate_holiday(s: Scene) -> None:
    _gone(s.post(f"/holidays/{s.ours.holiday.id}/reactivate", {"version": 1}))


def _leave(s: Scene) -> None:
    assert s.ours.leave.id not in _listed(s.get("/leave"))
    assert _listed(s.get("/leave", doctor_id=s.ours.doctor.id)) == set()


def _add_leave(s: Scene) -> None:
    _gone(s.post("/leave", {"doctor_id": s.ours.doctor.id, "date_from": TUE.isoformat()}))


def _edit_leave(s: Scene) -> None:
    _gone(s.patch(f"/leave/{s.ours.leave.id}", {"reason": "Invented X", "version": 1}))


def _deactivate_leave(s: Scene) -> None:
    _gone(s.post(f"/leave/{s.ours.leave.id}/deactivate", {"version": 1}))


def _reactivate_leave(s: Scene) -> None:
    _gone(s.post(f"/leave/{s.ours.leave.id}/reactivate", {"version": 1}))


def _book(s: Scene) -> None:
    base = {"date": MON.isoformat(), "start_time": "09:00", "source": "phone"}
    _gone(s.post("", {**base, "patient_id": s.ours.patient.id, "doctor_id": s.own_doctor.id}))
    _gone(s.post("", {**base, "patient_id": s.own_patient.id, "doctor_id": s.ours.doctor.id}))
    _gone(s.post("", {**base, "patient_id": s.own_patient.id, "doctor_id": s.own_doctor.id,
                      "branch_id": s.ours.branch.id}))  # fmt: skip
    for missed in (s.ours.stored_missed, s.ours.gone):  # Rebook of our missed appointment
        _gone(s.post("", {**base, "patient_id": s.own_patient.id, "doctor_id": s.own_doctor.id,
                          "rebooked_from_id": missed.id}))  # fmt: skip


def _arrived(s: Scene) -> None:
    r = s.get("/arrived")
    assert r.status_code == 200, r.text
    _clean(r)
    assert not {i["appointment_id"] for i in r.json()["items"]} & _ids(s)
    _gone(s.get("/arrived", doctor_id=s.ours.doctor.id))


def _missed(s: Scene) -> None:
    assert not _listed(s.get("/missed")) & _ids(s)


def _reschedule(s: Scene) -> None:
    body = {"date": MON.isoformat(), "start_time": "09:30", "doctor_id": s.own_doctor.id, "version": 1}
    _gone(s.post(f"/{s.ours.booked.id}/reschedule", body))


def _cancel(s: Scene) -> None:
    _gone(s.post(f"/{s.ours.booked.id}/cancel", {"reason": "Invented", "version": 1}))


def _arrive(s: Scene) -> None:
    for row in (s.ours.booked, s.ours.came):
        _gone(s.post(f"/{row.id}/arrive", {}))


def _close_missed(s: Scene) -> None:
    for row in (s.ours.gone, s.ours.stored_missed):
        _gone(s.post(f"/{row.id}/close-missed", {"reason": "Invented"}))


def _details(s: Scene) -> None:
    for row in s.ours.appointments:
        _gone(s.get(f"/{row.id}"))


CASES: dict[tuple[str, str], Callable[[Scene], None]] = {
    ("GET", f"{A}/day"): _day,
    ("GET", f"{A}/options"): _options,
    ("GET", f"{A}/slots"): _slots,
    ("GET", f"{A}/attention"): _attention,
    ("GET", f"{A}/holidays"): _holidays,
    ("POST", f"{A}/holidays"): _add_holiday,
    ("PATCH", f"{A}/holidays/{{holiday_id}}"): _edit_holiday,
    ("POST", f"{A}/holidays/{{holiday_id}}/deactivate"): _deactivate_holiday,
    ("POST", f"{A}/holidays/{{holiday_id}}/reactivate"): _reactivate_holiday,
    ("GET", f"{A}/leave"): _leave,
    ("POST", f"{A}/leave"): _add_leave,
    ("PATCH", f"{A}/leave/{{leave_id}}"): _edit_leave,
    ("POST", f"{A}/leave/{{leave_id}}/deactivate"): _deactivate_leave,
    ("POST", f"{A}/leave/{{leave_id}}/reactivate"): _reactivate_leave,
    ("POST", A): _book,
    ("GET", f"{A}/arrived"): _arrived,
    ("GET", f"{A}/missed"): _missed,
    ("POST", f"{A}/{{appointment_id}}/reschedule"): _reschedule,
    ("POST", f"{A}/{{appointment_id}}/cancel"): _cancel,
    ("POST", f"{A}/{{appointment_id}}/arrive"): _arrive,
    ("POST", f"{A}/{{appointment_id}}/close-missed"): _close_missed,
    ("GET", f"{A}/{{appointment_id}}"): _details,
}


def _module_routes() -> set[tuple[str, str]]:
    """(method, full path) of every route of the appointments module's own router, read from the
    application's route table, whatever its path."""
    from app.modules.appointments.routes import router

    own = {route.endpoint for route in router.routes if isinstance(route, APIRoute)}
    found: set[tuple[str, str]] = set()
    mounted = set()
    for ctx in iter_route_contexts(create_app().routes):
        route = ctx.original_route
        if isinstance(route, APIRoute) and route.endpoint in own:
            mounted.add(route.endpoint)
            found.update((method, ctx.path) for method in route.methods)
    assert mounted == own, "a route of the appointments router is not mounted in the application"
    return found


def test_every_appointments_route_has_an_isolation_case():
    routes = _module_routes()
    assert len(routes) >= 21, "route discovery found too few appointments routes"
    assert routes == set(CASES), {"without a case": routes - set(CASES), "stale cases": set(CASES) - routes}


def test_route_discovery_follows_the_appointments_router_not_a_path_prefix(monkeypatch):
    from app.modules.appointments.routes import router

    monkeypatch.setattr(router, "routes", list(router.routes))

    def probe() -> dict[str, str]:
        return {}

    router.add_api_route("/elsewhere/probe", probe, methods=["GET"])
    assert ("GET", f"{API}/elsewhere/probe") in _module_routes()


@pytest.mark.parametrize("route", sorted(CASES), ids=lambda r: f"{r[0]} {r[1]}")
def test_another_organisation_cannot_reach_this_organisation_through(route, client, db, world, other_world):
    scene = _org_scene(client, db, world, other_world)
    CASES[route](scene)
    assert scene.snapshot() == scene.before


@pytest.mark.parametrize("route", sorted(CASES), ids=lambda r: f"{r[0]} {r[1]}")
def test_another_branch_cannot_reach_this_branch_through(route, client, db, world):
    scene = _branch_scene(client, db, world)
    CASES[route](scene)
    assert scene.snapshot() == scene.before


# --- The doctor's own column (PRD req. 21; decision 3) --------------------------------------------

EVERY_APPOINTMENT_PERMISSION = [
    "appointments.view", "appointments.manage", "appointments.overbook", "appointments.schedule.manage",
    "patients.view", "patients.manage",
]  # fmt: skip


def test_a_doctor_without_view_all_gets_404_for_another_doctors_appointment(client, db, world):
    ours = _ours(db, world)
    a1 = ours.branch
    mine = doctor(db, a1, "Dr Invented Own Column")
    own_patient = patient(db, a1, "ZQA0002", "Invented Own Column Person", "+919000073002")
    own_row = appointment(db, own_patient, mine, MON, time(10))
    user = user_with(db, world, "orga.doctor.own", EVERY_APPOINTMENT_PERMISSION, a1)
    user.doctor_id = mine.id
    db.flush()
    scene = Scene(client=client, db=db, headers=sign_in(client, user.username), ours=ours,
                  own_branch=a1, own_doctor=mine, own_patient=own_patient)  # fmt: skip
    scene.before = scene.snapshot()
    for route in (
        ("GET", f"{A}/{{appointment_id}}"), ("POST", f"{A}/{{appointment_id}}/reschedule"),
        ("POST", f"{A}/{{appointment_id}}/cancel"), ("POST", f"{A}/{{appointment_id}}/arrive"),
        ("POST", f"{A}/{{appointment_id}}/close-missed"), ("GET", f"{A}/missed"),
        ("GET", f"{A}/arrived"), ("GET", f"{A}/leave"),
    ):  # fmt: skip
        CASES[route](scene)
    _gone(scene.get("/slots", doctor_id=ours.doctor.id, date=MON.isoformat()))
    base = {"date": MON.isoformat(), "start_time": "09:00", "source": "phone", "patient_id": own_patient.id}
    _gone(scene.post("", {**base, "doctor_id": ours.doctor.id}))
    for missed in (ours.stored_missed, ours.gone):
        _gone(scene.post("", {**base, "doctor_id": mine.id, "rebooked_from_id": missed.id}))
    body = scene.get("/day", date=MON.isoformat()).json()
    assert [c["doctor_id"] for c in body["columns"]] == [mine.id]
    assert {a["id"] for a in body["appointments"]} == {own_row.id}
    assert scene.get(f"/{own_row.id}").json()["appointment"]["id"] == own_row.id
    assert scene.snapshot() == scene.before


# --- Without the permission: 403 -------------------------------------------------------------------


def test_every_route_answers_403_without_the_permission(client, db, world):
    a1 = world.branches[0]
    user = user_with(db, world, "orga.no.appointments", ["patients.view"], a1)
    headers = {**sign_in(client, user.username), **key()}
    for method, path in sorted(CASES):
        url = path.replace("{appointment_id}", "1").replace("{holiday_id}", "1").replace("{leave_id}", "1")
        params = {"doctor_id": 1, "date": MON.isoformat()} if path.endswith("/slots") else None
        json = {} if method in ("POST", "PATCH") else None
        r = client.request(method, url, params=params, json=json, headers=headers)
        assert r.status_code == 403, (method, path, r.text)
