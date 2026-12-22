"""Calls and the Call outcomes master (F-16 slice 4; decision 7910169204 on #106, scope 3, decision 4; AC6;
REQ-FUP-005). End to end through the API. Every name, number and mobile is invented (inv#8)."""

from datetime import UTC, datetime, time, timedelta

import pytest
from sqlalchemy import func, select

from app.devdata.synthetic import Synthetic
from app.modules.audit.models import AuditLog
from app.modules.followups.models import FollowUpCall
from app.modules.followups.statuses import CLOSED
from app.modules.masters.models.lists import CallOutcome
from app.modules.masters.system_values import ensure_system_values
from tests.appointments_support import MON, appointment, error, ok
from tests.followups_support import SECRET_NOTE, F, key, make

STARTING = ["No answer", "Will call back", "Booked", "Not interested", "Wrong number"]
MASTERS = "/api/v1/admin/masters"


@pytest.fixture
def f(client, db, world) -> F:
    return make(client, db, world)


def _outcomes(f: F) -> list[CallOutcome]:
    return list(
        f.db.scalars(
            select(CallOutcome).where(CallOutcome.organisation_id == f.org).order_by(CallOutcome.sort_order)
        )
    )


# --- AC6: the master ------------------------------------------------------------------------------


def test_ac6_a_new_organisation_starts_with_the_five_outcomes_unlocked(f):
    rows = _outcomes(f)
    assert [r.name for r in rows] == STARTING
    assert all(r.system_code is None and r.is_active for r in rows)
    shown = ok(f.get("/options"))["outcomes"]
    assert [o["name"] for o in shown] == STARTING


def test_ac6_the_outcomes_are_given_once_and_a_renamed_or_deactivated_one_never_comes_back(f):
    rows = _outcomes(f)
    rows[0].name = "Invented: not answered"
    rows[1].is_active = False
    f.db.flush()
    ensure_system_values(f.db, f.org)
    ensure_system_values(f.db, f.org)
    f.db.flush()
    names = [r.name for r in _outcomes(f)]
    assert names[0] == "Invented: not answered" and len(names) == 5 and "No answer" not in names


def test_ac6_an_existing_organisation_gets_them_at_its_next_sync(db, world):
    org = Synthetic(db, seed=162).organisation("ORGF")
    assert (
        db.scalar(select(func.count()).select_from(CallOutcome).where(CallOutcome.organisation_id == org.id))
        == 0
    )
    ensure_system_values(db, org.id)
    db.flush()
    got = db.scalars(select(CallOutcome.name).where(CallOutcome.organisation_id == org.id)).all()
    assert sorted(got) == sorted(STARTING)


def test_ac6_the_master_behaves_as_an_f04_master(f):
    admin = f.c.admin
    client = f.c.client
    listed = ok(client.get(f"{MASTERS}/call-outcomes", headers=admin))
    assert {i["values"]["name"] for i in listed["items"]} == set(STARTING)
    assert not any(i["locked"] for i in listed["items"])
    made = ok(
        client.post(f"{MASTERS}/call-outcomes", json={"name": "Invented: busy"}, headers={**admin, **key()}),
        201,
    )
    error(
        client.post(f"{MASTERS}/call-outcomes", json={"name": "invented: BUSY"}, headers={**admin, **key()}),
        409,
        "duplicate_value",
    )
    starting = next(i for i in listed["items"] if i["values"]["name"] == "Wrong number")
    path = f"{MASTERS}/call-outcomes/{starting['id']}"
    rename = {"name": "Invented: wrong person", "version": starting["version"]}
    renamed = ok(client.patch(path, json=rename, headers=admin))
    ok(client.post(f"{path}/deactivate", json={"version": renamed["version"]}, headers=admin))
    assert "Invented: wrong person" not in {o["name"] for o in ok(f.get("/options"))["outcomes"]}
    assert made["values"]["name"] in {o["name"] for o in ok(f.get("/options"))["outcomes"]}
    error(client.get(f"{MASTERS}/call-outcomes", headers=f.c.users["reception"]), 403, "forbidden")


# --- AC6: a call on each of the four lists ----------------------------------------------------------


def test_ac6_a_call_on_a_follow_up_keeps_outcome_next_date_note_who_and_when(f):
    row = f.follow_up(due_in=1)
    outcome = f.outcome("Will call back")
    later = (f.today + timedelta(days=2)).isoformat()
    made = ok(f.call(follow_up_id=row.id, outcome_id=outcome.id, next_call_on=later, note=SECRET_NOTE), 201)[
        "call"
    ]
    assert (made["outcome"], made["next_call_on"], made["note"]) == ("Will call back", later, SECRET_NOTE)
    assert made["by"] and made["called_at"]
    (stored,) = f.calls(follow_up_id=row.id)
    assert (stored.outcome_id, stored.branch_id, stored.called_by) == (
        outcome.id,
        row.branch_id,
        made["called_by"],
    )
    item = {i["id"]: i for i in f.tab("due")["items"]}[row.id]
    assert item["last_call"]["outcome"] == "Will call back" and item["last_call"]["next_call_on"] == later
    history = ok(f.get("/calls", follow_up_id=row.id))["items"]
    assert [h["id"] for h in history] == [made["id"]]


def test_ac6_a_call_on_a_missed_appointment(f):
    c = f.c
    missed = appointment(f.db, c.p1, c.d1, f.today - timedelta(days=1), time(9))
    made = ok(f.call(appointment_id=missed.id), 201)["call"]
    assert made["appointment_id"] == missed.id
    item = f.tab("missed")["items"][0]
    assert item["last_call"]["id"] == made["id"]
    not_missed = appointment(f.db, c.p1, c.d1, MON, time(9))
    error(f.call(appointment_id=not_missed.id), 409, "appointment_not_missed")


def test_ac6_a_call_on_a_journey_with_sessions_not_booked(f):
    c = f.c
    journey = c.journey(c.p1)
    journey.planned_sessions = 3
    f.db.flush()
    made = ok(f.call(journey_id=journey.id), 201)["call"]
    assert f.tab("sessions")["items"][0]["last_call"]["id"] == made["id"]
    held = c.journey(c.p2, status="on_hold")
    error(f.call(journey_id=held.id), 409, "journey_not_active")


def test_ac6_an_inactive_outcome_is_refused_and_other_refusals(f):
    row = f.follow_up(due_in=1)
    gone = f.outcome("Invented old outcome")
    gone.is_active = False
    f.db.flush()
    assert (
        error(f.call(follow_up_id=row.id, outcome_id=gone.id), 422, "inactive_reference")["field"]
        == "outcome_id"
    )
    assert error(f.call(follow_up_id=row.id, outcome_id=None), 422, "required")["field"] == "outcome_id"
    error(f.call(follow_up_id=row.id, outcome_id=999_999_999), 422, "invalid_value")
    error(f.call(), 422, "invalid_value")  # no target
    error(f.call(follow_up_id=row.id, journey_id=f.c.journey(f.c.p1).id), 422, "invalid_value")  # two
    past = (f.today - timedelta(days=1)).isoformat()
    assert (
        error(f.call(follow_up_id=row.id, next_call_on=past), 422, "invalid_value")["field"] == "next_call_on"
    )
    closed = f.follow_up(due_in=1)
    closed.state, closed.closed_at, closed.close_reason = CLOSED, datetime.now(UTC), "Invented"
    f.db.flush()
    error(f.call(follow_up_id=closed.id), 409, "follow_up_not_open")
    error(f.call(follow_up_id=999_999_999), 404, "not_found")
    assert f.calls() == []


def test_calls_need_followups_manage_to_log_and_view_to_read(f):
    row = f.follow_up(due_in=1)
    for who in ("doctor", "manager", "pharmacist"):
        error(f.call(who, follow_up_id=row.id), 403, "forbidden")
    error(f.get("/calls", "doctor", follow_up_id=row.id), 403, "forbidden")
    ok(f.get("/calls", "manager", follow_up_id=row.id))
    error(f.get("/calls"), 422, "invalid_value")


def test_calls_are_never_edited_or_deleted_and_one_request_id_logs_one(f):
    from fastapi.routing import APIRoute

    from app.main import create_app

    routes = [r for r in create_app().routes if isinstance(r, APIRoute)]
    paths = [(m, r.path) for r in routes if r.path.startswith("/api/v1/followups") for m in r.methods]
    assert not any(m in ("DELETE", "PUT", "PATCH") for m, _ in paths), paths
    row = f.follow_up(due_in=1)
    body = {"follow_up_id": row.id, "outcome_id": f.outcome().id}
    idem = key()
    first = f.c.client.post("/api/v1/followups/calls", json=body, headers={**f.c.users["reception"], **idem})
    again = f.c.client.post("/api/v1/followups/calls", json=body, headers={**f.c.users["reception"], **idem})
    assert first.status_code == again.status_code == 201 and first.json() == again.json()
    assert len(f.calls(follow_up_id=row.id)) == 1


def test_the_note_is_masked_in_the_audit_and_never_in_an_error_or_the_log(f, caplog):
    row = f.follow_up(due_in=1)
    ok(f.call(follow_up_id=row.id, note=SECRET_NOTE), 201)
    rows = f.db.scalars(select(AuditLog).where(AuditLog.table_name == "follow_up_call")).all()
    assert rows and all(SECRET_NOTE not in str(a.after) for a in rows)
    gone = f.outcome("Invented gone")
    gone.is_active = False
    f.db.flush()
    r = f.call(follow_up_id=row.id, outcome_id=gone.id, note=SECRET_NOTE)
    assert r.status_code == 422 and SECRET_NOTE not in r.text
    assert SECRET_NOTE not in caplog.text


def test_the_list_can_be_ordered_by_the_next_call_date(f):
    soon, later, never = f.follow_up(due_in=0), f.follow_up(due_in=1), f.follow_up(due_in=2)
    ok(f.call(follow_up_id=later.id, next_call_on=(f.today + timedelta(days=5)).isoformat()), 201)
    ok(f.call(follow_up_id=soon.id, next_call_on=(f.today + timedelta(days=1)).isoformat()), 201)
    assert f.ids("due", order="next_call") == [soon.id, later.id, never.id]
    ok(f.call(follow_up_id=soon.id, next_call_on=(f.today + timedelta(days=9)).isoformat()), 201)
    assert f.ids("due", order="next_call") == [later.id, soon.id, never.id]  # the newest call counts
    assert f.calls().__len__() == 3 and FollowUpCall.__tablename__ == "follow_up_call"
