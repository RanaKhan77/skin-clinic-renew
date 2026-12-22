"""Isolation and rights of the follow-up module (F-16 slice 7; decision 7910169204 on #106, scope 6; AC9;
inv#2, inv#3). Every route, read from the route table, has an organisation case (another organisation's
administrator names this organisation's record) and a branch case (reception of the first branch names
the second branch's), and refuses a user without its permission. A route that names a record answers
404 and writes nothing; a list never shows it. Every name and number is invented (inv#8)."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Any

import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from sqlalchemy import func, select

from app.main import create_app
from app.modules.appointments.models import Appointment
from app.modules.consultations.models import FollowUp
from app.modules.followups.models import FollowUpCall
from app.modules.journeys.models import TreatmentJourney
from app.modules.patients.models import Patient
from tests.appointments_support import MON, appointment, error, ok, patient
from tests.conftest import sign_in
from tests.followups_support import BRANCH_HEADER, FOLLOWUPS, F, key, make

PREFIX = "/api/v1"


def _module_routes() -> set[tuple[str, str]]:
    found = set()
    for ctx in iter_route_contexts(create_app().routes):
        route = ctx.original_route
        if isinstance(route, APIRoute) and route.endpoint.__module__ == "app.modules.followups.routes":
            found.update((m, ctx.path.removeprefix(PREFIX)) for m in route.methods)
    return found


@dataclass
class Mine:
    """One branch's records."""

    who: Patient
    journey: TreatmentJourney
    row: FollowUp
    missed: Appointment
    coming: Appointment


@dataclass
class W:
    f: F
    outsider: dict[str, str]
    first: Mine
    second: Mine

    def named(self, case: str) -> Mine:
        return self.first if case == "org" else self.second

    def who(self, case: str) -> dict[str, str]:
        return self.outsider if case == "org" else self.f.c.users["reception"]

    def get(self, path: str, case: str, **params: Any) -> Any:
        return self.f.c.client.get(FOLLOWUPS + path, params=params, headers=self.who(case))

    def post(self, path: str, body: dict[str, Any], case: str) -> Any:
        return self.f.c.client.post(FOLLOWUPS + path, json=body, headers={**self.who(case), **key()})


@pytest.fixture
def w(client, db, world, other_world) -> W:
    f = make(client, db, world)
    c = f.c

    def records(who: Patient, branch: Any, at: time) -> Mine:
        journey = c.journey(who, branch=branch)
        journey.planned_sessions = 4
        return Mine(
            who=who,
            journey=journey,
            row=f.follow_up(who, due_in=0, journey=journey, branch_id=branch.id),
            missed=appointment(db, who, c.d1, f.today - timedelta(days=1), at, branch=branch),
            coming=appointment(db, who, c.d1, MON, at, branch=branch),
        )

    second = patient(db, c.a2, "ZFI0002", "Invented Second Branch Person", "+919000089002")
    gone = f.follow_up(second, due_in=0, branch_id=c.a2.id)
    gone.state, gone.closed_at, gone.close_reason = "closed", datetime.now(UTC), "Invented"
    made = W(
        f=f,
        outsider=sign_in(client, other_world.users["admin"].username),
        first=records(c.p1, c.a1, time(9)),
        second=records(second, c.a2, time(10)),
    )
    db.flush()
    return made


def _state(w: W) -> tuple[Any, ...]:
    db = w.f.db
    db.expire_all()
    counts = [db.scalar(select(func.count()).select_from(m)) for m in (FollowUp, FollowUpCall, Appointment)]
    rows = db.execute(select(FollowUp.id, FollowUp.state, FollowUp.version).order_by(FollowUp.id)).all()
    return (*counts, *map(tuple, rows))


def _not_found(r: Any) -> None:
    error(r, 404, "not_found")


# --- The cases --------------------------------------------------------------------------------------


def c_options(w: W, case: str) -> None:
    if case == "org":
        theirs = {o["id"] for o in ok(w.get("/options", "org"))["outcomes"]}
        mine = {o["id"] for o in ok(w.get("/options", "branch"))["outcomes"]}
        assert theirs and mine and not theirs & mine
    else:
        headers = {**w.who(case), BRANCH_HEADER: str(w.f.c.a2.id)}
        error(w.f.c.client.get(f"{FOLLOWUPS}/options", headers=headers), 403, "branch_forbidden")


def c_lists(w: W, case: str) -> None:
    for tab, of in (("due", "row"), ("missed", "missed"), ("sessions", "journey")):
        body = ok(w.get("", case, tab=tab))
        shown = {i["id"] for i in body["items"]}
        assert shown == (set() if case == "org" else {getattr(w.first, of).id}), (tab, case)
        assert body["counts"][tab] == len(shown)
    assert ok(w.get("", case, tab="due", q=w.named(case).who.patient_number))["items"] == []
    body = ok(w.get("", case, tab="closed"))
    assert body["items"] == [] and body["counts"]["closed"] == 0  # the other branch's closed one is hidden


def c_add(w: W, case: str) -> None:
    mine = w.named(case)
    due = (w.f.today + timedelta(days=1)).isoformat()
    body = {"patient_id": mine.who.id, "journey_id": mine.journey.id, "purpose": "Invented", "due_on": due}
    _not_found(w.post("", body, case))


def c_calls(w: W, case: str) -> None:
    mine = w.named(case)
    for name, row in (
        ("follow_up_id", mine.row),
        ("appointment_id", mine.missed),
        ("journey_id", mine.journey),
    ):
        _not_found(w.get("/calls", case, **{name: row.id}))


def c_log_call(w: W, case: str) -> None:
    mine = w.named(case)
    outcome = ok(w.get("/options", case))["outcomes"][0]["id"]
    for name, row in (
        ("follow_up_id", mine.row),
        ("appointment_id", mine.missed),
        ("journey_id", mine.journey),
    ):
        _not_found(w.post("/calls", {name: row.id, "outcome_id": outcome}, case))


def c_book(w: W, case: str) -> None:
    body = {"version": 1, "doctor_id": w.f.c.d1.id, "date": MON.isoformat(), "start_time": "09:30",
            "source": "phone"}  # fmt: skip
    _not_found(w.post(f"/{w.named(case).row.id}/book", body, case))


def _reason(action: str) -> Callable[[W, str], None]:
    def case_(w: W, case: str) -> None:
        body = {"version": 1, "reason": "Invented"}
        _not_found(w.post(f"/{w.named(case).row.id}/{action}", body, case))

    return case_


CASES: dict[tuple[str, str], Callable[[W, str], None]] = {
    ("GET", "/followups/options"): c_options,
    ("GET", "/followups"): c_lists,
    ("POST", "/followups"): c_add,
    ("POST", "/followups/calls"): c_log_call,
    ("GET", "/followups/calls"): c_calls,
    ("GET", "/followups/journeys/{journey_id}"): lambda w, case: _not_found(
        w.get(f"/journeys/{w.named(case).journey.id}", case)
    ),
    ("GET", "/followups/patients/{patient_id}/coming"): lambda w, case: _not_found(
        w.get(f"/patients/{w.named(case).who.id}/coming", case)
    ),
    ("POST", "/followups/{follow_up_id}/book"): c_book,
    ("POST", "/followups/{follow_up_id}/close"): _reason("close"),
    ("POST", "/followups/{follow_up_id}/reopen"): _reason("reopen"),
    ("GET", "/followups/{follow_up_id}"): lambda w, case: _not_found(w.get(f"/{w.named(case).row.id}", case)),
}
ROUTES = sorted(CASES)
_ids = lambda r: f"{r[0]} {r[1]}"  # noqa: E731


def test_the_route_table_is_covered_by_the_cases_of_this_file():
    assert _module_routes() == set(CASES)
    assert not {m for m, _ in CASES} & {"DELETE", "PUT", "PATCH"}


@pytest.mark.parametrize("case", ["org", "branch"])
@pytest.mark.parametrize("route", ROUTES, ids=_ids)
def test_ac9_another_organisations_or_branchs_records_cannot_be_reached(w: W, route, case):
    before = _state(w)
    CASES[route](w, case)
    assert _state(w) == before


# --- AC9: without its permission each route answers 403 --------------------------------------------

EVERY = ["followups.view", "followups.manage", "followups.create", "appointments.manage", "patients.view",
         "journeys.view", "journeys.view_all"]  # fmt: skip
NEEDS: dict[tuple[str, str], tuple[str, ...]] = {
    ("GET", "/followups/options"): ("followups.view", "followups.create"),
    ("GET", "/followups"): ("followups.view",),
    ("POST", "/followups"): ("followups.create",),
    ("POST", "/followups/calls"): ("followups.manage",),
    ("GET", "/followups/calls"): ("followups.view",),
    ("GET", "/followups/journeys/{journey_id}"): ("followups.view", "followups.create"),
    ("GET", "/followups/patients/{patient_id}/coming"): ("followups.view",),
    ("POST", "/followups/{follow_up_id}/book"): ("followups.manage",),
    ("POST", "/followups/{follow_up_id}/close"): ("followups.manage",),
    ("POST", "/followups/{follow_up_id}/reopen"): ("followups.manage",),
    ("GET", "/followups/{follow_up_id}"): ("followups.view",),
}


def test_ac9_without_its_permission_each_route_answers_403(w: W):
    assert set(NEEDS) == set(CASES)
    f, before = w.f, _state(w)
    ids = {"journey_id": w.first.journey.id, "patient_id": w.first.who.id, "follow_up_id": w.first.row.id}
    users: dict[tuple[str, ...], dict[str, str]] = {}
    for (method, path), codes in NEEDS.items():
        if codes not in users:
            users[codes] = f.c.user(permissions=[p for p in EVERY if p not in codes])
        body = {"json": {}} if method == "POST" else {}
        r = f.c.client.request(method, PREFIX + path.format(**ids), headers={**users[codes], **key()}, **body)
        error(r, 403, "forbidden")
    assert _state(w) == before


def test_a_follow_up_at_ones_branch_opens_though_the_patient_is_registered_at_another(w: W):
    """F-08 shows such an appointment at its own branch; the follow-up on the list opens, takes a call
    and closes in the same way. Booking it needs the patient, as F-08's booking does (404)."""
    f = w.f
    row = f.follow_up(w.second.who, due_in=0)
    assert row.id in f.ids("due")
    ok(f.get(f"/{row.id}"))
    ok(f.call(follow_up_id=row.id), 201)
    _not_found(f.book(row, start_time="09:45"))
    ok(f.close(row))
