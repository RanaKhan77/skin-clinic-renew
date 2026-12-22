"""The follow-up schema, statuses, settings and permissions (F-16 slice 1; decision 7910169204 on #106,
scope 1 and 6). Every name and number is invented (inv#8)."""

from datetime import UTC, datetime, time, timedelta

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError

from app.core.permissions import DEFAULT_ROLES, MODULE_TITLES, PERMISSIONS
from app.modules.consultations.models import FollowUp
from app.modules.followups.models import FollowUpCall
from app.modules.followups.statuses import BOOKED, CLOSED, CONSULTATION, MANUAL, OPEN
from tests.appointments_support import appointment
from tests.followups_support import F, make


@pytest.fixture
def f(client, db, world) -> F:
    return make(client, db, world)


def _fails(db, change) -> None:
    with pytest.raises(IntegrityError), db.begin_nested():
        change()
        db.flush()


def test_the_migration_adds_f16s_columns_and_the_two_tables(db):
    columns = {c["name"]: c for c in inspect(db.connection()).get_columns("follow_up")}
    for name in (
        "source", "purpose", "note", "state", "list_due_on", "list_journey_id", "appointment_id", "booked_at",
        "booked_by", "done_at", "closed_at", "closed_by", "close_reason", "reopened_at", "reopened_by",
        "reopen_reason",
    ):  # fmt: skip
        assert name in columns, name
    assert columns["consultation_id"]["nullable"] is True
    tables = set(inspect(db.connection()).get_table_names())
    assert {"follow_up_call", "call_outcome"} <= tables


def test_a_follow_up_added_by_hand_has_no_consultation_and_needs_a_purpose(f):
    row = f.follow_up()
    assert row.source == MANUAL and row.consultation_id is None and row.state == OPEN
    _fails(f.db, lambda: setattr(row, "purpose", None))
    f.db.expire(row)
    _fails(f.db, lambda: setattr(row, "source", CONSULTATION))  # a consultation follow-up names one


def test_a_booked_follow_up_names_its_appointment_and_an_open_one_none(f):
    c = f.c
    row = f.follow_up()
    _fails(f.db, lambda: setattr(row, "state", BOOKED))
    f.db.expire(row)
    booked = appointment(f.db, c.p1, c.d1, f.today + timedelta(days=14), time(9))
    _fails(f.db, lambda: setattr(row, "appointment_id", booked.id))  # open with an appointment


def test_closing_sets_who_when_and_why_together(f):
    row = f.follow_up()
    _fails(f.db, lambda: setattr(row, "state", CLOSED))
    f.db.expire(row)
    _fails(f.db, lambda: setattr(row, "close_reason", "Invented"))


def test_a_call_has_exactly_one_target(f):
    row = f.follow_up()
    journey = f.c.journey(f.c.p1)
    outcome = f.outcome()

    def call(**target):
        f.db.add(
            FollowUpCall(
                organisation_id=f.org, branch_id=f.c.a1.id, outcome_id=outcome.id,
                called_at=datetime.now(UTC), **target,
            )
        )  # fmt: skip

    _fails(f.db, lambda: call())
    _fails(f.db, lambda: call(follow_up_id=row.id, journey_id=journey.id))
    call(follow_up_id=row.id)
    f.db.flush()


def test_a_draft_consultation_follow_up_is_not_on_the_list(f):
    cid, _ = f.consultation(due_in=3)
    row = f.db.scalar(select(FollowUp).where(FollowUp.consultation_id == cid))
    assert row is not None and row.source == CONSULTATION and row.state is None and row.list_due_on is None


def test_the_three_codes_with_their_default_roles():
    assert {c for c in PERMISSIONS if c.startswith("followups.")} == {
        "followups.view", "followups.manage", "followups.create",
    }  # fmt: skip
    assert MODULE_TITLES["followups"] == "Follow-ups"
    assert set(DEFAULT_ROLES["followups.view"]) == {"admin", "manager", "reception"}
    assert set(DEFAULT_ROLES["followups.manage"]) == {"admin", "reception"}
    assert set(DEFAULT_ROLES["followups.create"]) == {"admin", "reception", "doctor", "procedure_staff"}
    assert not any(
        "pharmacist" in roles for code, roles in DEFAULT_ROLES.items() if code.startswith("followups.")
    )


def test_the_activity_history_names_the_two_new_tables():
    from app.modules.audit.activity import TABLE_LABELS

    assert TABLE_LABELS.get("follow_up_call") == "Follow-up call"
    assert TABLE_LABELS.get("call_outcome") == "Call outcome"
