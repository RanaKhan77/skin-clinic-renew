"""Close and reopen a follow-up (F-16 slice 5; decision 7910169204 on #106, decision 3; AC5). End to end
through the API. Every name and number is invented (inv#8)."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.modules.audit.models import AuditLog
from app.modules.followups.statuses import BOOKED, CLOSED, OPEN
from tests.appointments_support import error, ok
from tests.followups_support import SECRET_REASON, F, key, make


@pytest.fixture
def f(client, db, world) -> F:
    return make(client, db, world)


def test_ac5_a_close_keeps_who_when_and_why_and_takes_it_off_the_list(f):
    row = f.follow_up(due_in=1)
    body = ok(f.close(row))["follow_up"]
    stored = f.stored(row.id)
    assert (stored.state, stored.close_reason) == (CLOSED, SECRET_REASON)
    assert stored.closed_at is not None and stored.closed_by is not None
    assert body["status"] == CLOSED and body["close_reason"] == SECRET_REASON and body["closed_by"]
    assert row.id not in f.ids("due") and row.id not in f.ids("overdue")
    assert ok(f.get(f"/{row.id}"))["follow_up"]["status"] == CLOSED


def test_ac5_a_close_needs_a_reason(f):
    row = f.follow_up(due_in=1)
    assert error(f.close(row, reason=None), 422, "required")["field"] == "reason"
    assert error(f.close(row, reason="   "), 422, "required")["field"] == "reason"
    assert f.stored(row.id).state == OPEN


def test_ac5_a_reopen_with_a_reason_puts_it_back_on_its_list(f):
    row = f.follow_up(due_in=-10)
    ok(f.close(row))
    body = ok(f.reopen(row, reason="Invented: the patient called back"))["follow_up"]
    stored = f.stored(row.id)
    assert (stored.state, stored.closed_at, stored.close_reason) == (OPEN, None, None)
    assert stored.reopen_reason == "Invented: the patient called back" and stored.reopened_by is not None
    assert body["status"] == "overdue" and row.id in f.ids("overdue")
    error(f.reopen(row, reason=None), 422, "required")


def test_ac5_a_stale_copy_is_refused(f):
    row = f.follow_up(due_in=1)
    error(f.close(row, version=row.version + 3), 409, "stale_record")
    error(f.close(row, version=None), 422, "version_required")
    before_close = f.stored(row.id).version
    ok(f.close(row))
    error(f.reopen(row, version=before_close), 409, "stale_record")  # the copy from before the close
    assert f.stored(row.id).state == CLOSED


def test_only_an_open_follow_up_closes_and_only_a_closed_one_reopens(f):
    c = f.c
    row = f.follow_up(due_in=1, journey=c.journey(c.p1))
    error(f.reopen(row), 409, "follow_up_not_open")
    ok(f.book(row), 201)
    assert f.stored(row.id).state == BOOKED
    error(f.close(row), 409, "follow_up_not_open")
    error(f.close(f.follow_up(due_in=1), who="reception", version=None), 422, "version_required")


def test_close_and_reopen_need_followups_manage_and_a_request_id(f):
    row = f.follow_up(due_in=1)
    for who in ("manager", "doctor", "pharmacist"):
        error(f.close(row, who=who), 403, "forbidden")
    body = {"version": row.version, "reason": SECRET_REASON}
    r = f.c.client.post(f"/api/v1/followups/{row.id}/close", json=body, headers=f.c.users["reception"])
    error(r, 400, "idempotency_key_required")
    idem = key()
    first = f.c.client.post(
        f"/api/v1/followups/{row.id}/close", json=body, headers={**f.c.users["reception"], **idem}
    )
    again = f.c.client.post(
        f"/api/v1/followups/{row.id}/close", json=body, headers={**f.c.users["reception"], **idem}
    )
    assert first.status_code == again.status_code == 200 and first.json() == again.json()


def test_the_reasons_are_masked_in_the_audit_and_never_in_an_error_or_the_log(f, caplog):
    row = f.follow_up(due_in=1)
    ok(f.close(row))
    ok(f.reopen(row, reason=SECRET_REASON))
    rows = f.db.scalars(
        select(AuditLog).where(AuditLog.table_name == "follow_up", AuditLog.record_id == str(row.id))
    ).all()
    assert rows and all(SECRET_REASON not in str(a.after) + str(a.before) for a in rows)
    r = f.close(row, version=999)
    assert r.status_code == 409 and SECRET_REASON not in r.text
    assert SECRET_REASON not in caplog.text


def test_a_closed_follow_up_is_listed_on_its_journey_with_its_status(f):
    c = f.c
    journey = c.journey(c.p1)
    row = f.follow_up(due_in=1, journey=journey)
    ok(f.close(row))
    items = ok(f.get(f"/journeys/{journey.id}"))["items"]
    assert [(i["id"], i["status"]) for i in items] == [(row.id, CLOSED)]
    assert datetime.now(UTC) >= f.stored(row.id).closed_at


def test_who_closed_and_who_reopened_are_named_on_every_row(f):
    c = f.c
    journey = c.journey(c.p1)
    row = f.follow_up(due_in=1, journey=journey)
    closed = ok(f.close(row))["follow_up"]
    assert closed["closed_by_name"] and closed["closed_by"] and closed["reopened_by_name"] is None
    name = closed["closed_by_name"]
    assert ok(f.get(f"/{row.id}"))["follow_up"]["closed_by_name"] == name
    assert {i["id"]: i["closed_by_name"] for i in f.tab("closed")["items"]} == {row.id: name}
    assert ok(f.get(f"/journeys/{journey.id}"))["items"][0]["closed_by_name"] == name
    reopened = ok(f.reopen(row, who="admin"))["follow_up"]
    assert (
        reopened["closed_by_name"] is None
        and reopened["reopened_by_name"] == c.world.users["admin"].full_name
    )
    assert reopened["reopened_by_name"] != name
