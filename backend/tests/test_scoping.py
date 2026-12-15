"""Organisation and branch scoping (F-01-T04; REQ-ACC-004, REQ-ACC-005)."""

import pytest
from sqlalchemy import select

from app.core.errors import NotFound
from app.core.request_context import Actor
from app.core.scoping import ensure_visible, scoped
from app.modules.audit.models import AuditLog
from app.modules.audit.service import record_event
from tests.conftest import sign_in


def _actor(db, world, user_key) -> Actor:
    from app.modules.auth.deps import load_branches, load_permissions

    user = world.users[user_key]
    ids, default = load_branches(db, user)
    return Actor(
        user.id, user.organisation_id, ids, user.all_branches, default, load_permissions(db, user.id)
    )


@pytest.fixture
def events(db, world, other_world):
    a1, a2 = world.branches
    b1 = other_world.branches[0]
    for org, branch in ((world.organisation, a1), (world.organisation, a2), (other_world.organisation, b1)):
        record_event(db, "test_event", organisation_id=org.id, branch_id=branch.id, description="synthetic")
    db.flush()
    return a1, a2, b1


def _branches(db, query):
    return sorted(r.branch_id for r in db.scalars(query) if r.action == "test_event")


def test_desk_user_sees_only_their_branch(db, world, events):
    a1, a2, b1 = events
    actor = _actor(db, world, f"desk_{a1.code}")
    assert _branches(db, scoped(select(AuditLog), AuditLog, actor)) == [a1.id]


def test_all_branch_user_sees_every_branch_of_their_organisation_only(db, world, events):
    a1, a2, b1 = events
    actor = _actor(db, world, "admin")
    assert _branches(db, scoped(select(AuditLog), AuditLog, actor)) == sorted([a1.id, a2.id])


def test_asking_for_a_branch_not_held_returns_nothing(db, world, events):
    a1, a2, b1 = events
    actor = _actor(db, world, f"desk_{a1.code}")
    assert _branches(db, scoped(select(AuditLog), AuditLog, actor, branch_id=a2.id)) == []


def test_ensure_visible_hides_other_branch_and_organisation(db, world, other_world, events):
    a1, a2, b1 = events
    actor = _actor(db, world, f"desk_{a1.code}")
    rows = {r.branch_id: r for r in db.scalars(select(AuditLog).where(AuditLog.action == "test_event"))}
    assert ensure_visible(rows[a1.id], actor) is rows[a1.id]
    for other in (a2.id, b1.id):
        with pytest.raises(NotFound):
            ensure_visible(rows[other], actor)


def test_branch_header_for_an_unassigned_branch_is_refused(client, world):
    a1, a2 = world.branches
    headers = sign_in(client, world.users[f"desk_{a1.code}"].username)
    r = client.get("/api/v1/auth/me", headers={**headers, "X-Branch-Id": str(a2.id)})
    assert r.status_code == 403 and r.json()["error"]["code"] == "branch_forbidden"
    r = client.get("/api/v1/auth/me", headers={**headers, "X-Branch-Id": str(a1.id)})
    assert r.status_code == 200 and r.json()["active_branch_id"] == a1.id


def test_profile_lists_only_own_organisation_branches(client, world, other_world):
    headers = sign_in(client, world.users["admin"].username)
    ids = {b["id"] for b in client.get("/api/v1/auth/me", headers=headers).json()["branches"]}
    assert ids == {b.id for b in world.branches}
    assert not ids & {b.id for b in other_world.branches}
