"""Notifications (F-21-T01, F-21-T03; REQ-NTF-001, Master PRD §9; issue #29 decision AC1, AC2, AC4).

``notify`` addresses users, or a role within a branch; the bell API shows a user only their own
notifications, in their organisation. All names and texts are invented.
"""

import importlib
from types import ModuleType

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.devdata.synthetic import Synthetic, SyntheticWorld
from app.modules.access.defaults import SEEDED_ROLES
from app.modules.access.models import AppUser
from tests.conftest import PASSWORD, sign_in

API = "/api/v1/notifications"

# REQ-NTF-001 and §9: each kind with the role it is meant for.
EXPECTED_KINDS = {
    "patient_arrived": "doctor",
    "procedure_queued": "procedure_staff",
    "procedure_completed": "reception",
    "prescription_submitted": "pharmacist",
    "report_uploaded": "doctor",
    "approval_waiting": "manager",
    "discount_above_limit": "manager",
    "report_ready": "doctor",
    "follow_up_overdue": "reception",
    "low_stock": "pharmacist",
}


def _module(name: str) -> ModuleType:
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError:
        pytest.fail(f"{name} is missing: the notification service is not built yet")


def _service() -> ModuleType:
    return _module("app.modules.notifications.service")


def _model() -> type:
    return _module("app.modules.notifications.models").Notification  # type: ignore[no-any-return]


class People:
    def __init__(self, db: Session, world: SyntheticWorld) -> None:
        gen = Synthetic(db, seed=61)
        org = world.organisation
        self.b1, self.b2 = world.branches
        doctor = world.roles["doctor"]
        self.admin = world.users["admin"]
        self.desk1 = world.users[f"desk_{self.b1.code}"]
        self.desk2 = world.users[f"desk_{self.b2.code}"]
        self.doctor1 = gen.user(org, "orga.doctor.one", PASSWORD, roles=[doctor], branches=[self.b1])
        self.doctor2 = gen.user(org, "orga.doctor.two", PASSWORD, roles=[doctor], branches=[self.b2])
        self.doctor_all = gen.user(
            org, "orga.doctor.all", PASSWORD, roles=[doctor], branches=[self.b1], all_branches=True
        )
        self.doctor_blocked = gen.user(org, "orga.doctor.off", PASSWORD, roles=[doctor], branches=[self.b1])
        self.doctor_blocked.is_blocked = True
        self.reception1 = gen.user(
            org, "orga.reception.one", PASSWORD, roles=[world.roles["reception"]], branches=[self.b1]
        )
        db.flush()


@pytest.fixture
def people(db: Session, world: SyntheticWorld) -> People:
    return People(db, world)


def _notify(db: Session, world: SyntheticWorld, branch_id: int, **kw):  # type: ignore[no-untyped-def]
    kw.setdefault("kind", "approval_waiting")
    kw.setdefault("title", "Invented approval waits")
    rows = _service().notify(db, organisation_id=world.organisation.id, branch_id=branch_id, **kw)
    db.flush()
    return rows


def _count(db: Session, user: AppUser) -> int:
    model = _model()
    return db.scalar(select(func.count()).select_from(model).where(model.recipient_user_id == user.id)) or 0


# --- The kinds -----------------------------------------------------------------------------------


def test_kinds_of_req_ntf_001_and_section_9_are_declared_with_their_role():
    kinds = _module("app.modules.notifications.kinds").KINDS
    assert {code: kind.role for code, kind in kinds.items()} == EXPECTED_KINDS
    seeded = {r.code for r in SEEDED_ROLES}
    for code, kind in kinds.items():
        assert kind.role in seeded, code
        assert kind.label and kind.raised_by, code  # a readable name and the feature that raises it


# --- AC1: notify ---------------------------------------------------------------------------------


def test_notify_users_creates_one_notification_per_recipient(db, world, people):
    rows = _notify(
        db,
        world,
        people.b1.id,
        user_ids=[people.desk1.id, people.desk1.id, people.admin.id],
        record_table="branch",
        record_id=people.b1.id,
        link="/admin/locations",
    )
    assert sorted(r.recipient_user_id for r in rows) == sorted([people.desk1.id, people.admin.id])
    assert _count(db, people.desk1) == 1 and _count(db, people.admin) == 1
    row = rows[0]
    assert row.organisation_id == world.organisation.id and row.branch_id == people.b1.id
    assert row.kind == "approval_waiting" and row.title == "Invented approval waits"
    assert row.record_table == "branch" and row.record_id == str(people.b1.id)
    assert row.link == "/admin/locations" and row.read_at is None and row.created_at is not None


def test_notify_a_role_reaches_its_active_users_of_that_branch(db, world, people):
    # No addressees: the kind's own role (patient arrived -> doctor) within the branch.
    rows = _notify(db, world, people.b1.id, kind="patient_arrived", title="Invented patient arrived")
    got = {r.recipient_user_id for r in rows}
    assert got == {people.doctor1.id, people.doctor_all.id}
    assert len(rows) == len(got)
    # Another branch's doctor, a blocked doctor and other roles are not addressed.
    assert people.doctor2.id not in got and people.doctor_blocked.id not in got
    # An explicit role overrides the kind's role.
    rows = _notify(db, world, people.b1.id, kind="patient_arrived", role="reception")
    assert {r.recipient_user_id for r in rows} == {people.reception1.id}


def test_notify_users_outside_the_branch_or_organisation_get_nothing(db, world, other_world, people):
    foreign = other_world.users["admin"]
    rows = _notify(db, world, people.b1.id, user_ids=[foreign.id, people.desk2.id])
    assert rows == []
    assert _count(db, foreign) == 0 and _count(db, people.desk2) == 0


@pytest.mark.parametrize(
    "change",
    [
        {"kind": "no_such_kind"},
        {"role": "no_such_role"},
        {"link": "https://elsewhere.example/x"},
        {"link": "//elsewhere.example/x"},
        # Browsers drop tab, CR and LF before resolving a URL: "/\t/x.example" opens another site.
        {"link": "/\t/elsewhere.example"},
        {"link": "/\n/elsewhere.example"},
        {"link": "/\r/elsewhere.example"},
        {"link": "/\r\n/elsewhere.example"},
        {"link": "/admin\x00users"},
        {"link": "/admin\x1fusers"},
        {"link": "/admin\x7fusers"},
        {"link": "/admin users"},
        {"link": "/admin\u00a0users"},
        {"link": "/admin\u2028users"},
        {"link": "\t/admin/users"},
        {"link": "/admin/users\n"},
        {"link": "admin/users"},
        {"link": ""},
        {"title": ""},
    ],
)
def test_notify_refuses_bad_input(db, world, people, change):
    with pytest.raises(ValueError):
        _notify(db, world, people.b1.id, user_ids=[people.desk1.id], **change)


def test_notify_refuses_a_branch_of_another_organisation(db, world, other_world, people):
    with pytest.raises(ValueError):
        _notify(db, world, other_world.branches[0].id, user_ids=[people.desk1.id])


def test_notify_refuses_an_inactive_branch(db, world, people):
    people.b2.is_active = False
    db.flush()
    with pytest.raises(ValueError):
        _notify(db, world, people.b2.id, user_ids=[people.admin.id])
    assert _count(db, people.admin) == 0


@pytest.mark.parametrize(
    "link", ["/admin/users", "/admin/activity?type=update&page=2", "/patients/E2E-12#visits", "/a_b/c-d/~e.f"]
)
def test_notify_accepts_in_app_paths(db, world, people, link):
    rows = _notify(db, world, people.b1.id, user_ids=[people.desk1.id], link=link)
    assert [r.link for r in rows] == [link]


# --- AC1, AC2: the bell API ----------------------------------------------------------------------


def _seed_mine(db, world, people):  # type: ignore[no-untyped-def]
    titles = ["Invented first", "Invented second", "Invented third"]
    made = [_notify(db, world, people.b1.id, user_ids=[people.desk1.id], title=t)[0] for t in titles]
    _notify(db, world, people.b1.id, user_ids=[people.admin.id], title="Invented for the admin")
    return made


def test_list_shows_only_own_notifications_unread_first_and_paged(client, db, world, people):
    first, second, third = _seed_mine(db, world, people)
    headers = sign_in(client, people.desk1.username)
    r = client.post(f"{API}/{second.id}/read", headers=headers)
    assert r.status_code == 200, r.text

    body = client.get(API, headers=headers).json()
    assert body["total"] == 3 and body["unread"] == 2
    ids = [n["id"] for n in body["items"]]
    assert set(ids) == {first.id, second.id, third.id}
    assert ids[-1] == second.id  # read ones after the unread ones
    assert [n["is_read"] for n in body["items"]] == [False, False, True]
    assert "Invented for the admin" not in client.get(API, headers=headers).text
    item = body["items"][0]
    for key in ("kind", "kind_label", "title", "link", "record_table", "record_id", "created_at", "read_at"):
        assert key in item

    page1 = client.get(f"{API}?page=1&page_size=2", headers=headers).json()
    page2 = client.get(f"{API}?page=2&page_size=2", headers=headers).json()
    assert len(page1["items"]) == 2 and len(page2["items"]) == 1
    assert {n["id"] for n in page1["items"] + page2["items"]} == {first.id, second.id, third.id}
    assert page1["total"] == page2["total"] == 3


def test_unread_count_follows_mark_read_and_mark_all_read_and_both_repeat_safely(client, db, world, people):
    first, second, _ = _seed_mine(db, world, people)
    headers = sign_in(client, people.desk1.username)

    def unread() -> int:
        r = client.get(f"{API}/unread-count", headers=headers)
        assert r.status_code == 200, r.text
        return int(r.json()["unread"])

    assert unread() == 3
    one = client.post(f"{API}/{first.id}/read", headers=headers)
    assert one.status_code == 200 and one.json()["is_read"] is True
    again = client.post(f"{API}/{first.id}/read", headers=headers)
    assert again.status_code == 200 and again.json()["read_at"] == one.json()["read_at"]
    assert unread() == 2

    r = client.post(f"{API}/read-all", headers=headers)
    assert r.status_code == 200 and r.json() == {"marked": 2, "unread": 0}
    assert unread() == 0
    r = client.post(f"{API}/read-all", headers=headers)
    assert r.status_code == 200 and r.json() == {"marked": 0, "unread": 0}
    assert unread() == 0
    # Marking all read touches only one's own: the admin's stays unread.
    admin = sign_in(client, people.admin.username)
    assert client.get(f"{API}/unread-count", headers=admin).json()["unread"] == 1


def test_marking_another_users_or_organisations_notification_answers_404(
    client, db, world, other_world, people
):
    admins_own = _notify(db, world, people.b1.id, user_ids=[people.admin.id], title="Invented admin note")[0]
    foreign_admin = other_world.users["admin"]
    foreign = _service().notify(
        db,
        organisation_id=other_world.organisation.id,
        branch_id=other_world.branches[0].id,
        kind="low_stock",
        title="Zeta invented stock note",
        user_ids=[foreign_admin.id],
    )[0]
    db.flush()
    headers = sign_in(client, people.desk1.username)
    for row in (admins_own, foreign):
        r = client.post(f"{API}/{row.id}/read", headers=headers)
        assert r.status_code == 404, r.text
        db.refresh(row)
        assert row.read_at is None
    # The organisation's own administrator cannot mark another organisation's either.
    admin = sign_in(client, people.admin.username)
    assert client.post(f"{API}/{foreign.id}/read", headers=admin).status_code == 404
    listed = client.get(API, headers=admin)
    assert "Zeta invented stock note" not in listed.text
    assert client.post(f"{API}/read-all", headers=admin).json()["marked"] == 1
    db.refresh(foreign)
    assert foreign.read_at is None


def test_bell_routes_need_a_signed_in_user(client):
    for method, url in (
        ("GET", API),
        ("GET", f"{API}/unread-count"),
        ("POST", f"{API}/1/read"),
        ("POST", f"{API}/read-all"),
    ):
        assert client.request(method, url).status_code == 401, url


def test_unread_count_carries_the_refresh_interval_setting(client, db, world, people, set_setting):
    from app.modules.settings.service import get_setting

    headers = sign_in(client, people.desk1.username)
    r = client.get(f"{API}/unread-count", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["poll_seconds"] == get_setting("notifications.poll_seconds") == 60
    set_setting("notifications.poll_seconds", 120, organisation_id=world.organisation.id)
    assert client.get(f"{API}/unread-count", headers=headers).json()["poll_seconds"] == 120


def test_the_list_size_comes_from_the_organisation_setting(client, db, world, people, set_setting):
    _seed_mine(db, world, people)
    headers = sign_in(client, people.desk1.username)
    assert client.get(API, headers=headers).json()["page_size"] == 20
    set_setting("notifications.page_size", 5, organisation_id=world.organisation.id)
    assert client.get(API, headers=headers).json()["page_size"] == 5


def test_synthetic_notifications_are_invented_and_reach_only_the_user(db, world, people):
    made = Synthetic(db, seed=62).notifications(world, people.desk1)
    assert made == 3 and _count(db, people.desk1) == 3 and _count(db, people.admin) == 0
    model = _model()
    rows = db.scalars(select(model).where(model.recipient_user_id == people.desk1.id)).all()
    assert all("invented" in r.title.lower() for r in rows)
    assert sum(r.read_at is not None for r in rows) == 1


# --- Settings switch notifications.in_app_enabled (decision on issue #29) ------------------------


@pytest.fixture
def switched_off(db, world, set_setting):  # type: ignore[no-untyped-def]
    from app.modules.settings.catalogue import CATALOGUE

    entry = CATALOGUE["notifications.in_app_enabled"]
    assert entry.default is True and entry.scope == "organisation"  # on by default, per organisation
    assert entry.type == "bool" and entry.stage == "built"
    set_setting("notifications.in_app_enabled", False, organisation_id=world.organisation.id)


def test_switched_off_notify_stores_nothing(db, world, people, switched_off):
    assert _notify(db, world, people.b1.id, user_ids=[people.desk1.id]) == []
    assert _notify(db, world, people.b1.id, kind="patient_arrived") == []
    assert _count(db, people.desk1) == 0 and _count(db, people.doctor1) == 0
    with pytest.raises(ValueError):  # input is still checked
        _notify(db, world, people.b1.id, kind="no_such_kind")


def test_switched_off_the_api_answers_empty_and_tells_the_screen_to_hide_the_bell(
    client, db, world, people, set_setting
):
    _seed_mine(db, world, people)  # made while the switch was on
    headers = sign_in(client, people.desk1.username)
    on = client.get(f"{API}/unread-count", headers=headers).json()
    assert on["enabled"] is True and on["unread"] == 3
    set_setting("notifications.in_app_enabled", False, organisation_id=world.organisation.id)
    count = client.get(f"{API}/unread-count", headers=headers)
    assert count.status_code == 200 and count.json()["unread"] == 0 and count.json()["enabled"] is False
    listed = client.get(API, headers=headers)
    assert listed.status_code == 200
    assert listed.json() | {"page_size": 0} == {
        "items": [],
        "total": 0,
        "unread": 0,
        "page": 1,
        "page_size": 0,
    }
    marked = client.post(f"{API}/read-all", headers=headers)
    assert marked.status_code == 200 and marked.json() == {"marked": 0, "unread": 0}
    # Marking one read is a no-op success too, consistent with the count of 0.
    own = db.scalars(select(_model()).where(_model().recipient_user_id == people.desk1.id)).first()
    one = client.post(f"{API}/{own.id}/read", headers=headers)
    assert one.status_code == 200, one.text
    db.refresh(own)
    assert own.read_at is None
    assert client.get(f"{API}/unread-count", headers=headers).json()["unread"] == 0
    # Another user's notification still answers 404.
    admins = _notify_on(db, world, people)
    assert client.post(f"{API}/{admins.id}/read", headers=headers).status_code == 404


def test_switched_off_activity_history_is_not_affected(client, db, world, switched_off):
    headers = sign_in(client, world.users["admin"].username)
    branch = world.branches[0]
    current = client.get(f"/api/v1/admin/branches/{branch.id}", headers=headers).json()
    r = client.patch(
        f"/api/v1/admin/branches/{branch.id}",
        headers=headers,
        json={"version": current["version"], "name": "Invented Switch Clinic"},
    )
    assert r.status_code == 200, r.text
    found = client.get(
        "/api/v1/admin/activity",
        headers=headers,
        params={"table": "branch", "record_id": str(branch.id), "type": "update"},
    )
    assert found.status_code == 200 and found.json()["total"] == 1
    assert found.json()["items"][0]["after"] == {"name": "Invented Switch Clinic"}


def test_f21_migration_round_trips(engine):
    """Downgrade to F-21's parent (F-03's revision) removes the notification table and the audit
    search index; upgrade puts them back. Audit rows and F-03's tables are untouched."""
    from alembic.config import Config
    from sqlalchemy import inspect

    from alembic import command
    from app.core.db import _normalise
    from tests.conftest import BACKEND, TEST_URI

    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.attributes["database_uri"] = _normalise(TEST_URI)
    try:
        command.downgrade(cfg, "471d29e1a728")
        down_tables = set(inspect(engine).get_table_names())
        down_indexes = {i["name"] for i in inspect(engine).get_indexes("audit_log")}
    finally:
        command.upgrade(cfg, "head")
    assert "notification" not in down_tables and "audit_log" in down_tables
    assert "setting_value" in down_tables  # F-03 is untouched
    assert "ix_audit_log_org_user_time" not in down_indexes
    assert "notification" in set(inspect(engine).get_table_names())
    assert "ix_audit_log_org_user_time" in {i["name"] for i in inspect(engine).get_indexes("audit_log")}


def _notify_on(db, world, people):  # type: ignore[no-untyped-def]
    """An admin's notification written directly (the switch may be off for ``notify``)."""
    row = _model()(
        organisation_id=world.organisation.id,
        branch_id=people.b1.id,
        recipient_user_id=people.admin.id,
        kind="approval_waiting",
        title="Invented direct note",
    )
    db.add(row)
    db.flush()
    return row
