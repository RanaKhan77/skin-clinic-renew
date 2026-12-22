"""Isolation and acceptance tests of CAP-01 (F-02-T06; REQ-ACC-004, REQ-ACC-005, REQ-ACC-006;
AC-ACC-01 to AC-ACC-04; PRD req. 10 and 11; inv#2, inv#3, inv#8).

End to end through the API. AC-ACC-04 is checked per F-02 admin route: the routes are read from the
application's route table, and every one must have an isolation case in ``CASES`` below, so a new
admin route without a case fails ``test_every_admin_route_has_an_isolation_case``.

All names, codes and passwords are invented.
"""

import json
import tempfile
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.devdata.synthetic import Synthetic, SyntheticWorld
from app.main import create_app
from app.modules.access.models import AppUser, Role, UserBranch
from app.modules.audit.models import AuditLog
from app.modules.masters.models.lists import PaymentMode
from app.modules.migration import engine as migration_engine
from app.modules.migration.models import MasterReviewSignoff, MigrationValueMap
from app.modules.org.models import Branch, Department, Organisation
from tests.conftest import PASSWORD, sign_in
from tests.migration import fake_source

API = "/api/v1/admin"
AUTH = "/api/v1/auth"
ADMIN_PREFIX = "/api/v1/admin"
TEMP_PASSWORD = "Temp-start-7731"

# Values stored only in the other organisation (ORGB): none may appear in any ORGA response.
FOREIGN_HOLDER = "Zeta Licence Holder"
FOREIGN_DISPLAY = "Zeta Display Studio"
FOREIGN_HEADER = "Zeta header line"
FOREIGN_BRANCH_DISPLAY = "Zeta Branch Display"
FOREIGN_DEPARTMENT = "Zeta Foreign Suite"
FOREIGN_ROLE = "Zeta Foreign Role"


def _key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


def _department(db: Session, branch: Branch, code: str, name: str = "Invented Suite") -> Department:
    dept = Department(organisation_id=branch.organisation_id, branch_id=branch.id, code=code, name=name)
    db.add(dept)
    db.flush()
    return dept


# --- The other organisation --------------------------------------------------------------------


@dataclass
class Foreign:
    """ORGB and the rows of it the ORGA administrator tries to reach."""

    world: SyntheticWorld
    branch: Branch
    department: Department
    role: Role
    user: AppUser
    blocked_user: AppUser
    markers: list[str] = field(default_factory=list)

    @property
    def organisation(self) -> Organisation:
        return self.world.organisation

    def ids(self, kind: str) -> set[int]:
        if kind == "user":
            return {u.id for u in self.world.users.values()}
        if kind == "role":
            return {r.id for r in self.world.roles.values()} | {self.role.id}
        if kind == "branch":
            return {b.id for b in self.world.branches}
        raise ValueError(kind)


@pytest.fixture
def foreign(db: Session, other_world: SyntheticWorld) -> Foreign:
    org = other_world.organisation
    org.licence_holder = FOREIGN_HOLDER
    org.licence_users_allowed = 1
    org.display_name = FOREIGN_DISPLAY
    org.bill_header_lines = FOREIGN_HEADER
    branch = other_world.branches[0]
    branch.display_name = FOREIGN_BRANCH_DISPLAY
    department = _department(db, branch, "ZFS", FOREIGN_DEPARTMENT)
    role = Synthetic(db, seed=41).role(org, "zeta_role", ["admin.users.view"])
    role.name = FOREIGN_ROLE
    blocked = other_world.users[f"desk_{branch.code}"]
    blocked.is_blocked = True
    db.flush()
    users = list(other_world.users.values())
    markers = [
        FOREIGN_HOLDER,
        FOREIGN_DISPLAY,
        FOREIGN_HEADER,
        FOREIGN_BRANCH_DISPLAY,
        FOREIGN_DEPARTMENT,
        FOREIGN_ROLE,
        org.name,
        branch.name,
        *(u.username for u in users),
        *(u.full_name for u in users),
        *(u.mobile for u in users if u.mobile),
    ]
    return Foreign(other_world, branch, department, role, other_world.users["admin"], blocked, markers)


def _assert_no_foreign_text(r: Any, foreign: Foreign) -> None:
    text = r.text
    leaked = [m for m in foreign.markers if m and m in text]
    assert not leaked, f"{r.request.method} {r.request.url}: other organisation's data returned: {leaked}"


def _snapshot(db: Session, record: Any) -> dict[str, Any]:
    db.refresh(record)
    return {c.key: getattr(record, c.key) for c in record.__mapper__.column_attrs}


# --- AC5: the F-02 admin routes and their isolation cases ---------------------------------------


@dataclass
class Ctx:
    client: TestClient
    headers: dict[str, str]
    db: Session
    world: SyntheticWorld
    foreign: Foreign

    def call(self, method: str, url: str, body: Any = None) -> Any:
        r = self.client.request(method, url, headers={**self.headers, **_key()}, json=body)
        _assert_no_foreign_text(r, self.foreign)
        return r

    def not_found(self, method: str, url: str, body: Any = None) -> Any:
        r = self.call(method, url, body)
        assert r.status_code == 404, (method, url, r.status_code, r.text)
        return r

    def ok(self, method: str, url: str, body: Any = None, status: int = 200) -> Any:
        r = self.call(method, url, body)
        assert r.status_code == status, (method, url, r.status_code, r.text)
        return r


def _unchanged(ctx: Ctx, record: Any, action: Callable[[], Any]) -> None:
    before = _snapshot(ctx.db, record)
    action()
    assert _snapshot(ctx.db, record) == before


# Branches, departments, licence and branding (org/routes.py).


def _list_branches(ctx: Ctx) -> None:
    ids = {b["id"] for b in ctx.ok("GET", f"{API}/branches").json()}
    assert ids == {b.id for b in ctx.world.branches}
    assert not ids & ctx.foreign.ids("branch")


def _branch_options(ctx: Ctx) -> None:
    ctx.ok("GET", f"{API}/branches/options")


def _create_branch(ctx: Ctx) -> None:
    # The other organisation's branch code is free in this one: the new branch is ours alone.
    _unchanged(
        ctx,
        ctx.foreign.branch,
        lambda: ctx.ok(
            "POST", f"{API}/branches", {"code": ctx.foreign.branch.code, "name": "Own Annex"}, 201
        ),
    )
    made = ctx.db.scalar(select(Branch).where(Branch.name == "Own Annex"))
    assert made is not None and made.organisation_id == ctx.world.organisation.id


def _get_branch(ctx: Ctx) -> None:
    ctx.not_found("GET", f"{API}/branches/{ctx.foreign.branch.id}")


def _update_branch(ctx: Ctx) -> None:
    _unchanged(
        ctx,
        ctx.foreign.branch,
        lambda: ctx.not_found(
            "PATCH",
            f"{API}/branches/{ctx.foreign.branch.id}",
            {"version": 1, "name": "Taken Over", "is_active": False},
        ),
    )


def _list_departments(ctx: Ctx) -> None:
    ctx.not_found("GET", f"{API}/branches/{ctx.foreign.branch.id}/departments")
    own = ctx.ok("GET", f"{API}/branches/{ctx.world.branches[0].id}/departments").json()
    assert ctx.foreign.department.id not in {d["id"] for d in own}


def _create_department(ctx: Ctx) -> None:
    ctx.not_found(
        "POST", f"{API}/branches/{ctx.foreign.branch.id}/departments", {"code": "X1", "name": "Intruder"}
    )
    assert ctx.db.scalar(select(Department).where(Department.code == "X1")) is None


def _update_department(ctx: Ctx) -> None:
    _unchanged(
        ctx,
        ctx.foreign.department,
        lambda: ctx.not_found(
            "PATCH",
            f"{API}/departments/{ctx.foreign.department.id}",
            {"version": 1, "name": "Taken Over", "is_active": False},
        ),
    )


def _licence_status(ctx: Ctx) -> None:
    status = ctx.ok("GET", f"{API}/licence-status").json()
    assert status["licence_holder"] is None and status["users_allowed"] is None
    assert status["branches_active"] == len(ctx.world.branches)


def _get_licence(ctx: Ctx) -> None:
    assert ctx.ok("GET", f"{API}/organisation/licence").json()["licence_holder"] is None


def _save_licence(ctx: Ctx) -> None:
    _unchanged(
        ctx,
        ctx.foreign.organisation,
        lambda: ctx.ok(
            "PUT",
            f"{API}/organisation/licence",
            {"version": _org_version(ctx), "licence_holder": "Own Holder"},
        ),
    )
    ctx.db.refresh(ctx.world.organisation)
    assert ctx.world.organisation.licence_holder == "Own Holder"


def _org_version(ctx: Ctx) -> int:
    ctx.db.refresh(ctx.world.organisation)
    return ctx.world.organisation.version


def _get_org_branding(ctx: Ctx) -> None:
    assert ctx.ok("GET", f"{API}/organisation/branding").json()["display_name"] is None


def _save_org_branding(ctx: Ctx) -> None:
    _unchanged(
        ctx,
        ctx.foreign.organisation,
        lambda: ctx.ok(
            "PUT",
            f"{API}/organisation/branding",
            {"version": _org_version(ctx), "display_name": "Own Studio"},
        ),
    )
    ctx.db.refresh(ctx.world.organisation)
    assert ctx.world.organisation.display_name == "Own Studio"


def _get_branch_branding(ctx: Ctx) -> None:
    ctx.not_found("GET", f"{API}/branches/{ctx.foreign.branch.id}/branding")


def _save_branch_branding(ctx: Ctx) -> None:
    _unchanged(
        ctx,
        ctx.foreign.branch,
        lambda: ctx.not_found(
            "PUT",
            f"{API}/branches/{ctx.foreign.branch.id}/branding",
            {"version": 1, "display_name": "Taken Over"},
        ),
    )


# Users, roles and the permission matrix (access/routes.py).


def _list_users(ctx: Ctx) -> None:
    ids = {u["id"] for u in ctx.ok("GET", f"{API}/users").json()}
    assert ids >= {u.id for u in ctx.world.users.values()}
    assert not ids & ctx.foreign.ids("user")
    for q in (ctx.foreign.user.username, ctx.foreign.user.full_name):
        assert ctx.ok("GET", f"{API}/users?q={quote(q)}").json() == []
    assert not {u["id"] for u in ctx.ok("GET", f"{API}/users?blocked=true").json()} & ctx.foreign.ids("user")
    assert ctx.ok("GET", f"{API}/users?role_id={ctx.foreign.role.id}").json() == []


def _create_user(ctx: Ctx) -> None:
    world, foreign = ctx.world, ctx.foreign
    base = {
        "username": "orga.isolated",
        "full_name": "Isolated Invented",
        "mobile": "9000099001",
        "role_ids": [world.roles["reception"].id],
        "branch_ids": [world.branches[0].id],
        "department_ids": [],
    }
    for change in (
        {"role_ids": [foreign.role.id]},
        {"branch_ids": [foreign.branch.id], "default_branch_id": foreign.branch.id},
        {"department_ids": [foreign.department.id]},
    ):
        ctx.not_found("POST", f"{API}/users", {**base, **change})
    assert ctx.db.scalar(select(AppUser).where(AppUser.username == "orga.isolated")) is None


def _get_user(ctx: Ctx) -> None:
    for user in ctx.foreign.world.users.values():
        ctx.not_found("GET", f"{API}/users/{user.id}")


def _update_user(ctx: Ctx) -> None:
    _unchanged(
        ctx,
        ctx.foreign.user,
        lambda: ctx.not_found(
            "PATCH", f"{API}/users/{ctx.foreign.user.id}", {"version": 1, "full_name": "Taken Over"}
        ),
    )
    # An own user cannot be linked to the other organisation's roles, branches or departments.
    desk = ctx.world.users[f"desk_{ctx.world.branches[0].code}"]
    for change in (
        {"role_ids": [ctx.foreign.role.id]},
        {"branch_ids": [ctx.foreign.branch.id]},
        {"department_ids": [ctx.foreign.department.id]},
    ):
        ctx.not_found("PATCH", f"{API}/users/{desk.id}", {"version": desk.version, **change})
    links = ctx.db.scalars(select(UserBranch.branch_id).where(UserBranch.user_id == desk.id)).all()
    assert ctx.foreign.branch.id not in links


def _block_user(ctx: Ctx) -> None:
    _unchanged(
        ctx, ctx.foreign.user, lambda: ctx.not_found("POST", f"{API}/users/{ctx.foreign.user.id}/block")
    )


def _unblock_user(ctx: Ctx) -> None:
    blocked = ctx.foreign.blocked_user
    _unchanged(ctx, blocked, lambda: ctx.not_found("POST", f"{API}/users/{blocked.id}/unblock"))
    assert blocked.is_blocked is True


def _reset_password(ctx: Ctx) -> None:
    _unchanged(
        ctx,
        ctx.foreign.user,
        lambda: ctx.not_found(
            "POST", f"{API}/users/{ctx.foreign.user.id}/reset-password", {"temporary_password": TEMP_PASSWORD}
        ),
    )


def _list_roles(ctx: Ctx) -> None:
    ids = {r["id"] for r in ctx.ok("GET", f"{API}/roles").json()}
    assert ids == {r.id for r in ctx.world.roles.values()}
    assert not ids & ctx.foreign.ids("role")


def _list_permissions(ctx: Ctx) -> None:
    ctx.ok("GET", f"{API}/permissions")  # the code catalogue only: nothing organisation-owned


def _create_role(ctx: Ctx) -> None:
    # The other organisation's role code is free in this one: the new role is ours alone.
    _unchanged(
        ctx,
        ctx.foreign.role,
        lambda: ctx.ok("POST", f"{API}/roles", {"code": ctx.foreign.role.code, "name": "Own Role"}, 201),
    )
    made = ctx.db.scalars(select(Role).where(Role.code == ctx.foreign.role.code)).all()
    assert {r.organisation_id for r in made} == {ctx.world.organisation.id, ctx.foreign.organisation.id}


def _save_matrix(ctx: Ctx) -> None:
    foreign_role = ctx.foreign.role
    entry = {"role_id": foreign_role.id, "version": foreign_role.version, "permission_codes": []}
    _unchanged(ctx, foreign_role, lambda: ctx.not_found("PUT", f"{API}/roles/matrix", [entry]))
    seeded = ctx.foreign.world.roles["admin"]
    entry = {"role_id": seeded.id, "version": seeded.version, "permission_codes": []}
    _unchanged(ctx, seeded, lambda: ctx.not_found("PUT", f"{API}/roles/matrix", [entry]))


def _update_role(ctx: Ctx) -> None:
    for role in (ctx.foreign.role, ctx.foreign.world.roles["admin"]):
        _unchanged(
            ctx,
            role,
            lambda role=role: ctx.not_found(
                "PATCH", f"{API}/roles/{role.id}", {"version": 1, "name": "Taken Over", "is_active": False}
            ),
        )


# Activity history (audit/routes.py, F-21-T02): read-only search of the audit log.


def _activity(ctx: Ctx) -> None:
    foreign_rows = set(
        ctx.db.scalars(select(AuditLog.id).where(AuditLog.organisation_id == ctx.foreign.organisation.id))
    )
    assert foreign_rows, "the other organisation has audit rows to hide"
    body = ctx.ok("GET", f"{API}/activity?page_size=200").json()
    assert body["total"] >= 1 and not {r["id"] for r in body["items"]} & foreign_rows
    for query in (
        f"table=branch&record_id={ctx.foreign.branch.id}",
        f"user_id={ctx.foreign.user.id}",
        f"branch_id={ctx.foreign.branch.id}",
    ):
        assert ctx.ok("GET", f"{API}/activity?{query}").json()["total"] == 0, query


def _activity_options(ctx: Ctx) -> None:
    body = ctx.ok("GET", f"{API}/activity/options").json()
    assert not {u["id"] for u in body["users"]} & ctx.foreign.ids("user")
    assert not {b["id"] for b in body["branches"]} & ctx.foreign.ids("branch")


# Settings (settings/routes.py, F-03-T01). The real branch-, role- and user-scoped settings still
# wait for their features (Later stage), so built test entries of each scope are registered here.

SETTINGS = f"{API}/settings"


def _settings_test_entries(ctx: Ctx) -> None:
    from app.modules.settings.catalogue import CATALOGUE
    from app.modules.settings.registry import SettingDef

    entries = {
        "test.iso_branch": SettingDef(
            key="test.iso_branch", area="organisation", label="Iso branch", help="Invented",
            scope="branch", type="int", default=1, minimum=1, maximum=9,
        ),
        "test.iso_role": SettingDef(
            key="test.iso_role", area="organisation", label="Iso role", help="Invented",
            scope="role", type="int", default=1, minimum=1, maximum=9, role_combine="max",
        ),
        "test.iso_user": SettingDef(
            key="test.iso_user", area="organisation", label="Iso user", help="Invented",
            scope="user", type="int", default=1, minimum=1, maximum=9,
        ),
    }  # fmt: skip
    ctx.restore = dict(CATALOGUE)  # type: ignore[attr-defined]
    CATALOGUE.update(entries)


def _foreign_targets(ctx: Ctx) -> list[tuple[str, dict[str, int]]]:
    return [
        ("test.iso_branch", {"branch_id": ctx.foreign.branch.id}),
        ("test.iso_role", {"role_id": ctx.foreign.role.id}),
        ("test.iso_role", {"role_id": ctx.foreign.world.roles["admin"].id}),
        ("test.iso_user", {"user_id": ctx.foreign.user.id}),
    ]


def _with_entries(action: Callable[[Ctx], None]) -> Callable[[Ctx], None]:
    def run(ctx: Ctx) -> None:
        from app.modules.settings.catalogue import CATALOGUE

        _settings_test_entries(ctx)
        try:
            action(ctx)
        finally:
            CATALOGUE.clear()
            CATALOGUE.update(ctx.restore)  # type: ignore[attr-defined]

    return run


def _foreign_setting_rows(ctx: Ctx) -> int:
    from sqlalchemy import func

    from app.modules.access.defaults import ROLE_SETTINGS
    from app.modules.settings.models import SettingValue

    return (
        ctx.db.scalar(
            select(func.count())
            .select_from(SettingValue)
            .where(
                SettingValue.organisation_id == ctx.foreign.organisation.id,
                # the starting role values every organisation is given (F-11-T2, decision 7)
                SettingValue.key.not_in(list(ROLE_SETTINGS)),
            )
        )
        or 0
    )


def _setting_areas(ctx: Ctx) -> None:
    assert ctx.ok("GET", f"{SETTINGS}/areas").json()


@_with_entries
def _list_settings(ctx: Ctx) -> None:
    from app.modules.settings.models import SettingValue

    # A value stored only in ORGB is never shown to ORGA.
    ctx.db.add(SettingValue(
        organisation_id=ctx.foreign.organisation.id, key="files.max_upload_mb", scope="organisation",
        value=77,
    ))  # fmt: skip
    ctx.db.flush()
    rows = {e["key"]: e for e in ctx.ok("GET", f"{SETTINGS}?area=reports").json()}
    assert rows["files.max_upload_mb"]["value"] == 20
    for _, target in _foreign_targets(ctx):
        query = "&".join(f"{k}={v}" for k, v in target.items())
        ctx.not_found("GET", f"{SETTINGS}?area=organisation&{query}")


@_with_entries
def _put_setting(ctx: Ctx) -> None:
    for key, target in _foreign_targets(ctx):
        ctx.not_found("PUT", f"{SETTINGS}/{key}", {"value": 5, "version": None, **target})
    assert _foreign_setting_rows(ctx) == 0
    # An own organisation-wide value never touches ORGB.
    ctx.ok("PUT", f"{SETTINGS}/files.max_upload_mb", {"value": 30, "version": None})
    assert _foreign_setting_rows(ctx) == 0


@_with_entries
def _reset_setting(ctx: Ctx) -> None:
    from app.modules.settings.models import SettingValue

    foreign_row = SettingValue(
        organisation_id=ctx.foreign.organisation.id, key="test.iso_branch", scope="branch",
        branch_id=ctx.foreign.branch.id, value=7,
    )  # fmt: skip
    ctx.db.add(foreign_row)
    ctx.db.flush()
    for key, target in _foreign_targets(ctx):
        _unchanged(
            ctx, foreign_row,
            lambda key=key, target=target: ctx.not_found(
                "POST", f"{SETTINGS}/{key}/reset", {"version": 1, **target}
            ),
        )  # fmt: skip


# Number series (settings/routes.py, F-03-T03).

SERIES = f"{API}/number-series"


def _foreign_series(ctx: Ctx) -> Any:
    from app.modules.settings.models import NumberSeries

    series = NumberSeries(
        organisation_id=ctx.foreign.organisation.id, branch_id=ctx.foreign.branch.id, key="patient",
        pattern="ZETASERIES{number}", padding=0, reset_rule="never",
    )  # fmt: skip
    ctx.db.add(series)
    ctx.db.flush()
    return series


def _list_series(ctx: Ctx) -> None:
    _foreign_series(ctx)
    rows = ctx.ok("GET", SERIES).json()
    assert rows
    assert ctx.foreign.branch.id not in {r["branch_id"] for r in rows}
    assert "ZETASERIES" not in json.dumps(rows)


def _put_series(ctx: Ctx) -> None:
    series = _foreign_series(ctx)
    _unchanged(
        ctx, series,
        lambda: ctx.not_found("PUT", SERIES, {
            "branch_id": ctx.foreign.branch.id, "key": "patient", "pattern": "TAKEN{number}",
            "padding": 2, "reset_rule": "never", "next_number": 900, "version": series.version,
        }),
    )  # fmt: skip


# Print header (settings/routes.py, F-03-T04).

HEADER = f"{API}/print/header"


def _print_header(ctx: Ctx) -> None:
    ctx.not_found("GET", f"{HEADER}?branch_id={ctx.foreign.branch.id}")
    own = ctx.world.branches[0]
    body = ctx.ok("GET", f"{HEADER}?branch_id={own.id}").json()
    assert body["branch_id"] == own.id


# Masters (masters/routes.py, F-04-T1). Each case runs against a simple list, a rich master and a
# pharmacy master, and (F-04-T2) every clinical and pharmacy master, supplier and geography list;
# the other organisation's rows are made through its own administrator.

MASTERS = f"{API}/masters"
MASTER_SAMPLES = {
    "payment-modes": {"name": "Zeta Pay Mode", "code": "ZPM"},
    "tax-rates": {"name": "Zeta Tax Rate", "cgst_pct": "9", "sgst_pct": "9"},
    "purchase-types": {"name": "Zeta Purchase Type"},
    # F-04-T2: the clinical and pharmacy masters, suppliers and geography.
    "diagnosis-keywords": {"name": "Zeta Keyword"},
    "document-types": {"name": "Zeta Document Type", "applies_to": "Zeta Applies"},
    "investigation-categories": {"name": "Zeta Lab Group"},
    "investigations": {"name": "Zeta Investigation", "rate": "10.00"},
    "clinical-fields": {"label": "Zeta Vital", "field_type": "number"},
    "item-categories": {"name": "Zeta Item Category", "code": "ZIC"},
    "item-brands": {"name": "Zeta Brand"},
    "units": {"name": "Zeta Unit"},
    "shelves": {"name": "Zeta Shelf"},
    "generic-names": {"name": "Zeta Generic"},
    "countries": {"name": "Zeta Country"},
    "states": {"name": "Zeta State", "gst_state_code": "93"},
    "places": {"name": "Zeta Place"},
    "cities": {"name": "Zeta City"},
    "medicines": {"name": "Zeta Medicine", "item_code": "ZMED-1"},
    "suppliers": {"name": "Zeta Supplier", "code": "ZSUP"},
    # F-14-T1: the Stock adjustment reasons master.
    "stock-adjustment-reasons": {"name": "Zeta Reason", "direction": "out"},
    # F-04-T3: doctors, treatment categories and treatments.
    "doctors": {"name": "Zeta Doctor", "consultation_fee": "500.00"},
    "treatment-categories": {"name": "Zeta Treatment Category", "default_sessions": 3},
    "treatments": {"name": "Zeta Treatment", "clinical_type": "cosmetic", "code": "ZTRT"},
}


def _marker(body: dict[str, Any]) -> str:
    """The display text of a sample (a clinical field has a label instead of a name)."""
    return str(body.get("name") or body["label"])


def _foreign_masters(ctx: Ctx) -> dict[str, Any]:
    """One row of each sample master in ORGB, made by ORGB's administrator; their names become
    markers that may never appear in an ORGA response."""
    headers = sign_in(ctx.client, ctx.foreign.user.username)
    made = {}
    for master, body in MASTER_SAMPLES.items():
        r = ctx.client.post(f"{MASTERS}/{master}", headers={**headers, **_key()}, json=body)
        assert r.status_code == 201, r.text
        made[master] = r.json()
        ctx.foreign.markers.append(_marker(body))
    return made


def _foreign_row(ctx: Ctx, master: str, row_id: int) -> Any:
    from app.modules.masters.catalogue import MASTERS as CATALOGUE

    return ctx.db.get(CATALOGUE[master].model, row_id)


def _masters_catalogue(ctx: Ctx) -> None:
    _foreign_masters(ctx)
    entries = {m["key"]: m for m in ctx.ok("GET", MASTERS).json()}
    # Counts are the own organisation's: one locked Cash, nothing of ORGB.
    assert entries["payment-modes"]["counts"] == {"active": 1, "inactive": 0}
    assert entries["tax-rates"]["counts"] == {"active": 0, "inactive": 0}


def _list_master(ctx: Ctx) -> None:
    foreign = _foreign_masters(ctx)
    for master, row in foreign.items():
        listed = ctx.ok("GET", f"{MASTERS}/{master}?status=all").json()
        assert row["id"] not in {r["id"] for r in listed["items"]}
        found = ctx.ok("GET", f"{MASTERS}/{master}?q={quote(_marker(MASTER_SAMPLES[master]))}").json()
        assert found == {"items": [], "total": 0}


def _create_master(ctx: Ctx) -> None:
    # The other organisation's names are free in this one: the new rows are ours alone. Our own
    # row echoes the shared name, so the names stop being markers; ORGB's other text still is.
    foreign = _foreign_masters(ctx)
    names = {_marker(body) for body in MASTER_SAMPLES.values()}
    ctx.foreign.markers[:] = [m for m in ctx.foreign.markers if m not in names]
    for master, body in MASTER_SAMPLES.items():
        record = _foreign_row(ctx, master, foreign[master]["id"])
        made = _unchanged_result(ctx, record, lambda master=master, body=body: ctx.ok(
            "POST", f"{MASTERS}/{master}", body, 201
        ))  # fmt: skip
        assert _foreign_row(ctx, master, made.json()["id"]).organisation_id == ctx.world.organisation.id


def _unchanged_result(ctx: Ctx, record: Any, action: Callable[[], Any]) -> Any:
    before = _snapshot(ctx.db, record)
    result = action()
    assert _snapshot(ctx.db, record) == before
    return result


def _get_master(ctx: Ctx) -> None:
    for master, row in _foreign_masters(ctx).items():
        ctx.not_found("GET", f"{MASTERS}/{master}/{row['id']}")


def _update_master(ctx: Ctx) -> None:
    for master, row in _foreign_masters(ctx).items():
        _unchanged(
            ctx, _foreign_row(ctx, master, row["id"]),
            lambda master=master, row=row: ctx.not_found(
                "PATCH", f"{MASTERS}/{master}/{row['id']}", {"version": row["version"], "name": "Taken Over"}
            ),
        )  # fmt: skip


def _status_master(action: str) -> Callable[[Ctx], None]:
    def run(ctx: Ctx) -> None:
        for master, row in _foreign_masters(ctx).items():
            record = _foreign_row(ctx, master, row["id"])
            if action == "reactivate":
                record.is_active = False
                ctx.db.flush()
            _unchanged(
                ctx, record,
                lambda master=master, row=row, record=record: ctx.not_found(
                    "POST", f"{MASTERS}/{master}/{row['id']}/{action}", {"version": record.version}
                ),
            )  # fmt: skip

    return run


# Doctor and treatment child rows (masters/routes.py, F-04-T3): ORGB's doctor with a branch link,
# timings and a linked user, and ORGB's treatment with a rate and a required detail, all made by
# ORGB's administrator. ORGA's own doctor and treatment are used to send ORGB's ids in the body.

DOCTORS = f"{MASTERS}/doctors"
TREATMENTS = f"{MASTERS}/treatments"
FOREIGN_REQUIREMENT = "Zeta Required Detail"


@dataclass
class ForeignChildren:
    doctor: dict[str, Any]
    treatment: dict[str, Any]
    rate: dict[str, Any]
    requirement: dict[str, Any]


def _foreign_children(ctx: Ctx) -> ForeignChildren:
    headers = sign_in(ctx.client, ctx.foreign.user.username)
    branch_id = ctx.foreign.branch.id

    def ok(method: str, url: str, body: Any, status: int = 200) -> Any:
        r = ctx.client.request(method, url, headers={**headers, **_key()}, json=body)
        assert r.status_code == status, r.text
        return r.json()

    doctor = ok("POST", DOCTORS, {"name": "Zeta Child Doctor"}, 201)
    ok("PUT", f"{DOCTORS}/{doctor['id']}/branches", {"version": doctor["version"], "branch_ids": [branch_id]})
    version = ok("GET", f"{DOCTORS}/{doctor['id']}/branches", None)["version"]
    version = ok(
        "PUT", f"{DOCTORS}/{doctor['id']}/schedule?branch_id={branch_id}",
        {"version": version, "rows": [{"weekday": 1, "start_time": "09:00", "end_time": "12:00"}]},
    )["version"]  # fmt: skip
    ok("PUT", f"{DOCTORS}/{doctor['id']}/user", {"version": version, "user_id": ctx.foreign.user.id})
    doctor = ok("GET", f"{DOCTORS}/{doctor['id']}", None)
    treatment = ok("POST", TREATMENTS, {"name": "Zeta Child Treatment", "clinical_type": "cosmetic"}, 201)
    rate = ok(
        "POST",
        f"{TREATMENTS}/{treatment['id']}/rates",
        {"amount": "777.00", "effective_from": "2098-01-01"},
        201,
    )
    saved = ok(
        "PUT", f"{TREATMENTS}/{treatment['id']}/requirements",
        {"version": treatment["version"], "items": [{"label": FOREIGN_REQUIREMENT, "detail_type": "text"}]},
    )  # fmt: skip
    treatment = ok("GET", f"{TREATMENTS}/{treatment['id']}", None)
    ctx.foreign.markers.extend(["Zeta Child Doctor", "Zeta Child Treatment", FOREIGN_REQUIREMENT])
    return ForeignChildren(doctor, treatment, rate, saved["items"][0])


def _own_doctor(ctx: Ctx) -> dict[str, Any]:
    doctor = ctx.ok("POST", DOCTORS, {"name": "Invented Own Doctor"}, 201).json()
    branch_id = ctx.world.branches[0].id
    ctx.ok(
        "PUT", f"{DOCTORS}/{doctor['id']}/branches", {"version": doctor["version"], "branch_ids": [branch_id]}
    )
    return ctx.ok("GET", f"{DOCTORS}/{doctor['id']}").json()


def _own_treatment(ctx: Ctx) -> dict[str, Any]:
    return ctx.ok(
        "POST", TREATMENTS, {"name": "Invented Own Treatment", "clinical_type": "cosmetic"}, 201
    ).json()


def _doctor_record(ctx: Ctx, doctor_id: int) -> Any:
    from app.modules.masters.models.doctors import Doctor

    return ctx.db.get(Doctor, doctor_id)


def _treatment_record(ctx: Ctx, treatment_id: int) -> Any:
    from app.modules.masters.models.treatments import ProcedureMaster

    return ctx.db.get(ProcedureMaster, treatment_id)


def _get_doctor_branches(ctx: Ctx) -> None:
    theirs = _foreign_children(ctx)
    ctx.not_found("GET", f"{DOCTORS}/{theirs.doctor['id']}/branches")


def _put_doctor_branches(ctx: Ctx) -> None:
    theirs = _foreign_children(ctx)
    d = theirs.doctor
    _unchanged(ctx, _doctor_record(ctx, d["id"]), lambda: ctx.not_found(
        "PUT", f"{DOCTORS}/{d['id']}/branches", {"version": d["version"], "branch_ids": []}
    ))  # fmt: skip
    own = _own_doctor(ctx)
    r = ctx.not_found(
        "PUT", f"{DOCTORS}/{own['id']}/branches",
        {"version": own["version"], "branch_ids": [ctx.foreign.branch.id]},
    )  # fmt: skip
    assert r.json()["error"]["field"] == "branch_ids"


def _get_doctor_schedule(ctx: Ctx) -> None:
    theirs = _foreign_children(ctx)
    ctx.not_found("GET", f"{DOCTORS}/{theirs.doctor['id']}/schedule?branch_id={ctx.foreign.branch.id}")
    own = _own_doctor(ctx)
    ctx.not_found("GET", f"{DOCTORS}/{own['id']}/schedule?branch_id={ctx.foreign.branch.id}")


def _put_doctor_schedule(ctx: Ctx) -> None:
    theirs = _foreign_children(ctx)
    d = theirs.doctor
    for branch_id in (ctx.foreign.branch.id, ctx.world.branches[0].id):
        url = f"{DOCTORS}/{d['id']}/schedule?branch_id={branch_id}"
        _unchanged(ctx, _doctor_record(ctx, d["id"]), lambda url=url: ctx.not_found(
            "PUT", url, {"version": d["version"], "rows": []}
        ))  # fmt: skip
    own = _own_doctor(ctx)
    ctx.not_found(
        "PUT", f"{DOCTORS}/{own['id']}/schedule?branch_id={ctx.foreign.branch.id}",
        {"version": own["version"], "rows": []},
    )  # fmt: skip


def _get_doctor_user(ctx: Ctx) -> None:
    theirs = _foreign_children(ctx)
    ctx.not_found("GET", f"{DOCTORS}/{theirs.doctor['id']}/user")


def _put_doctor_user(ctx: Ctx) -> None:
    theirs = _foreign_children(ctx)
    d = theirs.doctor
    _unchanged(ctx, ctx.foreign.user, lambda: ctx.not_found(
        "PUT", f"{DOCTORS}/{d['id']}/user", {"version": d["version"], "user_id": None}
    ))  # fmt: skip
    own = _own_doctor(ctx)
    _unchanged(ctx, ctx.foreign.user, lambda: ctx.not_found(
        "PUT", f"{DOCTORS}/{own['id']}/user", {"version": own["version"], "user_id": ctx.foreign.user.id}
    ))  # fmt: skip


def _get_treatment_rates(ctx: Ctx) -> None:
    theirs = _foreign_children(ctx)
    ctx.not_found("GET", f"{TREATMENTS}/{theirs.treatment['id']}/rates")


def _add_treatment_rate(ctx: Ctx) -> None:
    theirs = _foreign_children(ctx)
    t = theirs.treatment
    _unchanged(ctx, _treatment_record(ctx, t["id"]), lambda: ctx.not_found(
        "POST", f"{TREATMENTS}/{t['id']}/rates", {"amount": "1.00", "effective_from": "2099-01-01"}
    ))  # fmt: skip
    from app.modules.masters.models.treatments import ProcedureRate

    assert ctx.db.query(ProcedureRate).filter(ProcedureRate.procedure_master_id == t["id"]).count() == 1


def _withdraw_treatment_rate(ctx: Ctx) -> None:
    from app.modules.masters.models.treatments import ProcedureRate

    theirs = _foreign_children(ctx)
    t, rate = theirs.treatment, theirs.rate
    record = ctx.db.get(ProcedureRate, rate["id"])
    _unchanged(ctx, record, lambda: ctx.not_found(
        "POST", f"{TREATMENTS}/{t['id']}/rates/{rate['id']}/deactivate", {"version": rate["version"]}
    ))  # fmt: skip
    own = _own_treatment(ctx)
    _unchanged(ctx, record, lambda: ctx.not_found(
        "POST", f"{TREATMENTS}/{own['id']}/rates/{rate['id']}/deactivate", {"version": rate["version"]}
    ))  # fmt: skip


def _get_treatment_requirements(ctx: Ctx) -> None:
    theirs = _foreign_children(ctx)
    ctx.not_found("GET", f"{TREATMENTS}/{theirs.treatment['id']}/requirements")


def _put_treatment_requirements(ctx: Ctx) -> None:
    from app.modules.masters.models.treatments import ProcedureRequirement

    theirs = _foreign_children(ctx)
    t, req = theirs.treatment, theirs.requirement
    record = ctx.db.get(ProcedureRequirement, req["id"])
    _unchanged(ctx, _treatment_record(ctx, t["id"]), lambda: ctx.not_found(
        "PUT", f"{TREATMENTS}/{t['id']}/requirements", {"version": t["version"], "items": []}
    ))  # fmt: skip
    own = _own_treatment(ctx)
    taken = {"id": req["id"], "label": "Taken Over", "detail_type": "text"}
    _unchanged(ctx, record, lambda: ctx.not_found(
        "PUT", f"{TREATMENTS}/{own['id']}/requirements", {"version": own["version"], "items": [taken]}
    ))  # fmt: skip


# Excel import (masters/routes.py, F-04-T4): ORGB's sample rows and doctor with timings exist; ORGA's
# template lists none of them, and ORGA's file naming them matches nothing of ORGB, refers to nothing
# of ORGB and changes nothing of ORGB.

IMPORT_MASTERS = ("medicines", "suppliers", "investigations", "states", "doctors", "treatments")


def _workbook(headers: list[str], rows: list[list[Any]]) -> bytes:
    import io

    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Data"
    ws.append(headers)
    for row in rows:
        ws.append(row)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _cells(content: bytes) -> list[str]:
    import io

    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(content))
    return [str(c) for ws in wb.worksheets for row in ws.iter_rows(values_only=True) for c in row if c]


def _sample_file(master: str) -> bytes:
    """ORGA's file with ORGB's sample row of ``master`` (the same names and codes)."""
    from app.modules.masters.catalogue import MASTERS as CATALOGUE

    fields = CATALOGUE[master].field_map
    body = MASTER_SAMPLES[master]
    return _workbook([fields[name].label for name in body], [list(body.values())])


def _reference_file() -> bytes:
    """ORGA's medicine that names ORGB's item category and brand."""
    return _workbook(["Item code", "Name", "Category", "Brand"],
                     [["OWN-IMP-1", "Invented Own Import", "Zeta Item Category", "Zeta Brand"]])  # fmt: skip


def _import(ctx: Ctx, master: str, step: str, data: bytes) -> Any:
    headers = {**ctx.headers, **_key()}
    files = {"file": ("invented.xlsx", data, "application/octet-stream")}
    r = ctx.client.post(f"{MASTERS}/{master}/import/{step}", headers=headers, files=files)
    _assert_no_foreign_text(r, ctx.foreign)
    assert r.status_code == 200, (master, step, r.status_code, r.text)
    return r.json()


def _import_template(ctx: Ctx) -> None:
    _foreign_masters(ctx)
    _foreign_children(ctx)
    for master in (*IMPORT_MASTERS, "doctor-timings"):
        r = ctx.client.get(f"{MASTERS}/{master}/import/template", headers=ctx.headers)
        assert r.status_code == 200, r.text
        cells = " | ".join(_cells(r.content))
        leaked = [m for m in ctx.foreign.markers if m and m in cells]
        assert not leaked, f"{master} template lists the other organisation's values: {leaked}"
        assert ctx.foreign.branch.code not in cells.split(" | ")


def _import_step(step: str) -> Callable[[Ctx], None]:
    def run(ctx: Ctx) -> None:
        foreign = _foreign_masters(ctx)
        # ORGA's own file echoes the shared names: they stop being markers; ORGB's other text stays.
        names = {_marker(body) for body in MASTER_SAMPLES.values()}
        ctx.foreign.markers[:] = [m for m in ctx.foreign.markers if m not in names]
        # ORGB's category and brand cannot be referred to (before ORGA has rows of the same names).
        report = _import(ctx, "medicines", step, _reference_file())
        codes = {e["field"]: e["code"] for e in report["rows"][0]["errors"]}
        assert codes == {"item_category_id": "unknown_reference", "item_brand_id": "unknown_reference"}
        for master in MASTER_SAMPLES:
            record = _foreign_row(ctx, master, foreign[master]["id"])
            report = _unchanged_result(ctx, record, lambda master=master: _import(
                ctx, master, step, _sample_file(master)
            ))  # fmt: skip
            assert [r["action"] for r in report["rows"]] == ["add"], (master, report)
            assert report["rows"][0]["errors"] == [], (master, report)

    return run


# Admin > Migration: the master review (migration/routes.py, F-05-T4). ORGB has a trial run with
# value maps; the ORGA administrator reaches none of it.

MIGRATION = f"{API}/migration"


def _foreign_migration(ctx: Ctx) -> Any:
    """A trial run of ORGB from an invented source; its enquiry source becomes a marker."""
    with tempfile.TemporaryDirectory() as folder:
        path = fake_source.build(Path(folder) / "other.db")
        run = migration_engine.run_migration(
            ctx.db,
            organisation_id=ctx.foreign.organisation.id,
            operator_id=ctx.foreign.user.id,
            kind="trial",
            reader_factory=lambda: fake_source.reader(path),
        )
    assert run.status == "succeeded", run.stop_reason
    ctx.foreign.markers.extend(["Invented Newspaper", "Invented Agent One", "Invented Cream"])
    return run


def _foreign_value_map(ctx: Ctx) -> MigrationValueMap:
    found = ctx.db.scalar(
        select(MigrationValueMap).where(
            MigrationValueMap.organisation_id == ctx.foreign.organisation.id,
            MigrationValueMap.kind == "payment_mode",
        )
    )
    assert found is not None
    return found


def _list_migration_runs(ctx: Ctx) -> None:
    _foreign_migration(ctx)
    assert ctx.ok("GET", f"{MIGRATION}/runs").json() == []


def _get_migration_run(ctx: Ctx) -> None:
    run = _foreign_migration(ctx)
    ctx.not_found("GET", f"{MIGRATION}/runs/{run.id}")


def _migration_review(ctx: Ctx) -> None:
    _foreign_migration(ctx)
    review = ctx.ok("GET", f"{MIGRATION}/review").json()
    assert review["last_run"] is None and review["masters"] == [] and review["inactive"] == []
    assert review["seeded"] == [] and review["value_maps"] == [] and review["signoff"]["state"] == "none"


def _list_value_maps(ctx: Ctx) -> None:
    _foreign_migration(ctx)
    foreign_modes = {
        p.id
        for p in ctx.db.scalars(
            select(PaymentMode).where(PaymentMode.organisation_id == ctx.foreign.organisation.id)
        )
    }
    # ORGA has a value map of its own, so the list and its targets are not empty by default.
    own_modes = {
        p.id: p.name
        for p in ctx.db.scalars(
            select(PaymentMode).where(
                PaymentMode.organisation_id == ctx.world.organisation.id, PaymentMode.is_active.is_(True)
            )
        )
    }
    assert own_modes
    own = MigrationValueMap(
        organisation_id=ctx.world.organisation.id,
        kind="payment_mode",
        source="Tbl_PaymentDetails.mode",
        old_value="Invented Own Mode",
        old_value_key="invented own mode",
        row_count=1,
        target_table="payment_mode",
        target_id=next(iter(own_modes)),
        proposed_by="rule",
    )
    ctx.db.add(own)
    ctx.db.flush()
    data = ctx.ok("GET", f"{MIGRATION}/value-maps?kind=payment_mode").json()
    assert [i["id"] for i in data["items"]] == [own.id]
    targets = {t["id"] for t in data["targets"]}
    assert targets and targets <= set(own_modes)
    assert not targets & foreign_modes


def _update_value_map(ctx: Ctx) -> None:
    _foreign_migration(ctx)
    foreign = _foreign_value_map(ctx)
    _unchanged(
        ctx,
        foreign,
        lambda: ctx.not_found(
            "PATCH",
            f"{MIGRATION}/value-maps/{foreign.id}",
            {"not_a_value": True, "version": foreign.version},
        ),
    )


def _sign_off_review(ctx: Ctx) -> None:
    run = _foreign_migration(ctx)
    ctx.not_found("POST", f"{MIGRATION}/review/sign-off", {"run_id": run.id})
    assert ctx.db.scalars(select(MasterReviewSignoff)).all() == []


CASES: dict[tuple[str, str], Callable[[Ctx], None]] = {
    ("GET", "/api/v1/admin/branches"): _list_branches,
    ("GET", "/api/v1/admin/branches/options"): _branch_options,
    ("POST", "/api/v1/admin/branches"): _create_branch,
    ("GET", "/api/v1/admin/branches/{branch_id}"): _get_branch,
    ("PATCH", "/api/v1/admin/branches/{branch_id}"): _update_branch,
    ("GET", "/api/v1/admin/branches/{branch_id}/departments"): _list_departments,
    ("POST", "/api/v1/admin/branches/{branch_id}/departments"): _create_department,
    ("PATCH", "/api/v1/admin/departments/{department_id}"): _update_department,
    ("GET", "/api/v1/admin/licence-status"): _licence_status,
    ("GET", "/api/v1/admin/organisation/licence"): _get_licence,
    ("PUT", "/api/v1/admin/organisation/licence"): _save_licence,
    ("GET", "/api/v1/admin/organisation/branding"): _get_org_branding,
    ("PUT", "/api/v1/admin/organisation/branding"): _save_org_branding,
    ("GET", "/api/v1/admin/branches/{branch_id}/branding"): _get_branch_branding,
    ("PUT", "/api/v1/admin/branches/{branch_id}/branding"): _save_branch_branding,
    ("GET", "/api/v1/admin/users"): _list_users,
    ("POST", "/api/v1/admin/users"): _create_user,
    ("GET", "/api/v1/admin/users/{user_id}"): _get_user,
    ("PATCH", "/api/v1/admin/users/{user_id}"): _update_user,
    ("POST", "/api/v1/admin/users/{user_id}/block"): _block_user,
    ("POST", "/api/v1/admin/users/{user_id}/unblock"): _unblock_user,
    ("POST", "/api/v1/admin/users/{user_id}/reset-password"): _reset_password,
    ("GET", "/api/v1/admin/roles"): _list_roles,
    ("GET", "/api/v1/admin/permissions"): _list_permissions,
    ("POST", "/api/v1/admin/roles"): _create_role,
    ("PUT", "/api/v1/admin/roles/matrix"): _save_matrix,
    ("PATCH", "/api/v1/admin/roles/{role_id}"): _update_role,
    ("GET", "/api/v1/admin/activity"): _activity,
    ("GET", "/api/v1/admin/activity/options"): _activity_options,
    ("GET", "/api/v1/admin/settings/areas"): _setting_areas,
    ("GET", "/api/v1/admin/settings"): _list_settings,
    ("PUT", "/api/v1/admin/settings/{key}"): _put_setting,
    ("POST", "/api/v1/admin/settings/{key}/reset"): _reset_setting,
    ("GET", "/api/v1/admin/number-series"): _list_series,
    ("PUT", "/api/v1/admin/number-series"): _put_series,
    ("GET", "/api/v1/admin/print/header"): _print_header,
    ("GET", "/api/v1/admin/masters"): _masters_catalogue,
    ("GET", "/api/v1/admin/masters/{master}"): _list_master,
    ("POST", "/api/v1/admin/masters/{master}"): _create_master,
    ("GET", "/api/v1/admin/masters/{master}/{record_id}"): _get_master,
    ("PATCH", "/api/v1/admin/masters/{master}/{record_id}"): _update_master,
    ("POST", "/api/v1/admin/masters/{master}/{record_id}/deactivate"): _status_master("deactivate"),
    ("POST", "/api/v1/admin/masters/{master}/{record_id}/reactivate"): _status_master("reactivate"),
    ("GET", "/api/v1/admin/masters/doctors/{doctor_id}/branches"): _get_doctor_branches,
    ("PUT", "/api/v1/admin/masters/doctors/{doctor_id}/branches"): _put_doctor_branches,
    ("GET", "/api/v1/admin/masters/doctors/{doctor_id}/schedule"): _get_doctor_schedule,
    ("PUT", "/api/v1/admin/masters/doctors/{doctor_id}/schedule"): _put_doctor_schedule,
    ("GET", "/api/v1/admin/masters/doctors/{doctor_id}/user"): _get_doctor_user,
    ("PUT", "/api/v1/admin/masters/doctors/{doctor_id}/user"): _put_doctor_user,
    ("GET", "/api/v1/admin/masters/treatments/{treatment_id}/rates"): _get_treatment_rates,
    ("POST", "/api/v1/admin/masters/treatments/{treatment_id}/rates"): _add_treatment_rate,
    (
        "POST",
        "/api/v1/admin/masters/treatments/{treatment_id}/rates/{rate_id}/deactivate",
    ): _withdraw_treatment_rate,
    ("GET", "/api/v1/admin/masters/treatments/{treatment_id}/requirements"): _get_treatment_requirements,
    ("PUT", "/api/v1/admin/masters/treatments/{treatment_id}/requirements"): _put_treatment_requirements,
    ("GET", "/api/v1/admin/masters/{master}/import/template"): _import_template,
    ("POST", "/api/v1/admin/masters/{master}/import/preview"): _import_step("preview"),
    ("POST", "/api/v1/admin/masters/{master}/import/save"): _import_step("save"),
    ("GET", "/api/v1/admin/migration/runs"): _list_migration_runs,
    ("GET", "/api/v1/admin/migration/runs/{run_id}"): _get_migration_run,
    ("GET", "/api/v1/admin/migration/review"): _migration_review,
    ("GET", "/api/v1/admin/migration/value-maps"): _list_value_maps,
    ("PATCH", "/api/v1/admin/migration/value-maps/{entry_id}"): _update_value_map,
    ("POST", "/api/v1/admin/migration/review/sign-off"): _sign_off_review,
}


def _admin_routes() -> set[tuple[str, str]]:
    """(method, full path) of every admin route (F-02, F-21), read from the application's route table."""
    found: set[tuple[str, str]] = set()
    for ctx in iter_route_contexts(create_app().routes):
        route = ctx.original_route
        if isinstance(route, APIRoute) and ctx.path.startswith(ADMIN_PREFIX):
            found.update((method, ctx.path) for method in route.methods)
    return found


def test_every_admin_route_has_an_isolation_case():
    routes = _admin_routes()
    assert len(routes) > 20, "route discovery found too few admin routes"
    missing = sorted(routes - set(CASES))
    stale = sorted(set(CASES) - routes)
    assert not missing, f"Admin routes without an isolation case in CASES: {missing}"
    assert not stale, f"Isolation cases for routes that no longer exist: {stale}"


@pytest.mark.parametrize("route", sorted(CASES), ids=lambda r: f"{r[0]} {r[1]}")
def test_ac_acc_04_admin_route_keeps_to_the_organisation(route, client, world, foreign, db):
    """AC-ACC-04: nothing of another organisation is returned; its ids answer 404 and stay unchanged."""
    headers = sign_in(client, world.users["admin"].username)  # every permission, every branch
    CASES[route](Ctx(client, headers, db, world, foreign))


def test_ac_acc_04_me_and_sign_in_carry_only_the_own_organisation(client, world, foreign):
    r = client.post(f"{AUTH}/login", json={"login": world.users["admin"].username, "password": PASSWORD})
    assert r.status_code == 200
    _assert_no_foreign_text(r, foreign)
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    me = client.get(f"{AUTH}/me", headers=headers)
    assert me.status_code == 200
    _assert_no_foreign_text(me, foreign)
    # The other organisation's branch cannot be chosen as the active branch.
    r = client.get(f"{AUTH}/me", headers={**headers, "X-Branch-Id": str(foreign.branch.id)})
    assert r.status_code == 403 and r.json()["error"]["code"] == "branch_forbidden"


# --- AC1 (AC-ACC-01): a receptionist of one branch ----------------------------------------------


@pytest.fixture
def receptionist(db: Session, world: SyntheticWorld) -> AppUser:
    """A receptionist of the first branch only. Besides the seeded Receptionist role they hold an
    extra role with the admin view and manage codes: the strongest case, where only the branch
    assignment keeps the other branch's records out of reach."""
    held = world.branches[0]
    gen = Synthetic(db, seed=43)
    extra = gen.role(
        world.organisation,
        "desk_admin_rights",
        ["admin.branches.view", "admin.branches.manage", "admin.users.view", "admin.users.manage"],
    )
    return gen.user(
        world.organisation,
        "orga.reception",
        PASSWORD,
        roles=[world.roles["reception"], extra],
        branches=[held],
    )


def test_ac_acc_01_receptionist_gets_404_for_another_branchs_records(client, world, db, receptionist):
    held, other = world.branches
    own_dept = _department(db, held, "OWN", "Own Suite")
    other_dept = _department(db, other, "OTH", "Other Suite")
    other_desk = world.users[f"desk_{other.code}"]
    own_desk = world.users[f"desk_{held.code}"]
    headers = sign_in(client, receptionist.username)

    # Their own branch answers.
    assert client.get(f"{API}/branches/{held.id}", headers=headers).status_code == 200
    depts = client.get(f"{API}/branches/{held.id}/departments", headers=headers).json()
    assert {d["id"] for d in depts} == {own_dept.id}
    assert client.get(f"{API}/users/{own_desk.id}", headers=headers).status_code == 200

    # Another branch's department and user-branch records, typed by id: 404, never 403.
    for method, url, body in (
        ("get", f"{API}/branches/{other.id}", None),
        ("get", f"{API}/branches/{other.id}/departments", None),
        ("patch", f"{API}/departments/{other_dept.id}", {"version": 1, "name": "Changed"}),
        ("patch", f"{API}/branches/{other.id}", {"version": 1, "name": "Changed"}),
        ("post", f"{API}/branches/{other.id}/departments", {"code": "X3", "name": "Intruder"}),
        ("get", f"{API}/users/{other_desk.id}", None),
        ("patch", f"{API}/users/{other_desk.id}", {"version": 1, "full_name": "Changed"}),
        ("post", f"{API}/users/{other_desk.id}/block", None),
        ("post", f"{API}/users/{other_desk.id}/reset-password", {"temporary_password": TEMP_PASSWORD}),
        ("patch", f"{API}/users/{own_desk.id}", {"version": own_desk.version, "branch_ids": [other.id]}),
        (
            "patch",
            f"{API}/users/{own_desk.id}",
            {"version": own_desk.version, "department_ids": [other_dept.id]},
        ),
    ):
        r = client.request(method, url, headers={**headers, **_key()}, json=body)
        assert r.status_code == 404, (method, url, r.status_code, r.text)
        assert "Other Suite" not in r.text and other_desk.full_name not in r.text

    # Lists hold only their branch.
    assert {b["id"] for b in client.get(f"{API}/branches", headers=headers).json()} == {held.id}
    listed = {u["id"] for u in client.get(f"{API}/users", headers=headers).json()}
    assert own_desk.id in listed and other_desk.id not in listed
    assert world.users["admin"].id not in listed  # holds every branch, so more than theirs

    # The branch header of an unassigned branch is refused, whatever the route.
    for url in (f"{AUTH}/me", f"{API}/branches", f"{API}/users"):
        r = client.get(url, headers={**headers, "X-Branch-Id": str(other.id)})
        assert r.status_code == 403 and r.json()["error"]["code"] == "branch_forbidden", url
    assert client.get(f"{AUTH}/me", headers={**headers, "X-Branch-Id": str(held.id)}).status_code == 200

    db.refresh(other_dept)
    db.refresh(other_desk)
    assert other_dept.name == "Other Suite" and other_desk.full_name != "Changed"


# --- Branch-limited visibility of users without an active branch (T2 review, finding F2) --------


@pytest.fixture
def branch_admin(db: Session, world: SyntheticWorld) -> AppUser:
    gen = Synthetic(db, seed=44)
    role = gen.role(world.organisation, "branch_user_admin", ["admin.users.view", "admin.users.manage"])
    return gen.user(
        world.organisation, "orga.branchadmin", PASSWORD, roles=[role], branches=[world.branches[0]]
    )


def _stranded_users(db: Session, world: SyntheticWorld) -> list[AppUser]:
    """Two users outside every branch-limited administrator's reach: one whose only branch was
    deactivated, one with no branch link at all."""
    held, other = world.branches
    gen = Synthetic(db, seed=45)
    role = world.roles["reception"]
    in_closed = gen.user(world.organisation, "orga.closedbranch", PASSWORD, roles=[role], branches=[other])
    unlinked = gen.user(world.organisation, "orga.nobranch", PASSWORD, roles=[role], branches=[])
    other.is_active = False
    db.flush()
    return [in_closed, unlinked]


def test_branch_limited_admin_does_not_see_users_without_one_of_their_branches(
    client, world, db, branch_admin
):
    """PRD req. 10 / inv#2: a branch-limited administrator sees only users of their own branches.
    A user with no active link to an active branch belongs to none of them, so only an
    all-branches administrator sees and manages them."""
    stranded = _stranded_users(db, world)
    headers = sign_in(client, branch_admin.username)

    listed = {u["id"] for u in client.get(f"{API}/users", headers=headers).json()}
    own_desk = world.users[f"desk_{world.branches[0].code}"]
    assert own_desk.id in listed
    for user in stranded:
        assert user.id not in listed, user.username
        for method, url, body in (
            ("get", f"{API}/users/{user.id}", None),
            ("patch", f"{API}/users/{user.id}", {"version": 1, "full_name": "Changed"}),
            ("post", f"{API}/users/{user.id}/block", None),
            ("post", f"{API}/users/{user.id}/reset-password", {"temporary_password": TEMP_PASSWORD}),
        ):
            r = client.request(method, url, headers=headers, json=body)
            assert r.status_code == 404, (user.username, method, url, r.status_code)

    admin = sign_in(client, world.users["admin"].username)
    listed = {u["id"] for u in client.get(f"{API}/users", headers=admin).json()}
    assert {u.id for u in stranded} <= listed
    for user in stranded:
        assert client.get(f"{API}/users/{user.id}", headers=admin).status_code == 200


# --- AC2 (AC-ACC-02): a blocked user ------------------------------------------------------------


def test_ac_acc_02_blocked_user_cannot_sign_in_and_their_records_keep_their_name(
    client, world, db, receptionist
):
    admin = sign_in(client, world.users["admin"].username)
    headers = sign_in(client, receptionist.username)
    made = client.post(
        f"{API}/branches/{world.branches[0].id}/departments",
        headers={**headers, **_key()},
        json={"code": "BLK", "name": "Made Before Block"},
    )
    assert made.status_code == 201, made.text
    name = receptionist.full_name

    r = client.post(f"{API}/users/{receptionist.id}/block", headers=admin)
    assert r.status_code == 200 and r.json()["is_blocked"] is True

    refused = client.post(f"{AUTH}/login", json={"login": receptionist.username, "password": PASSWORD})
    assert refused.status_code == 401 and refused.json()["error"]["code"] == "account_disabled"
    assert client.get(f"{AUTH}/me", headers=headers).status_code == 401  # the held session stops too

    # The user is kept and shown with their name, blocked.
    shown = client.get(f"{API}/users/{receptionist.id}", headers=admin).json()
    assert shown["full_name"] == name and shown["is_blocked"] is True
    blocked = {u["id"]: u for u in client.get(f"{API}/users?blocked=true", headers=admin).json()}
    assert blocked[receptionist.id]["full_name"] == name

    # The record and the audit row they created still point at them, so they show their name.
    dept = db.get(Department, made.json()["id"])
    assert db.get(AppUser, dept.created_by).full_name == name
    audit = db.scalar(
        select(AuditLog).where(
            AuditLog.table_name == "department",
            AuditLog.record_id == str(dept.id),
            AuditLog.action == "insert",
        )
    )
    assert audit is not None and db.get(AppUser, audit.user_id).full_name == name
    listed = client.get(f"{API}/branches/{world.branches[0].id}/departments", headers=admin).json()
    assert "Made Before Block" in {d["name"] for d in listed}


# --- AC3 (AC-ACC-03): a permission change applies at the next request ---------------------------


def _role(client: TestClient, headers: dict[str, str], role_id: int) -> dict[str, Any]:
    return next(r for r in client.get(f"{API}/roles", headers=headers).json() if r["id"] == role_id)


def test_ac_acc_03_role_permission_change_applies_at_the_next_request(client, world, db):
    gen = Synthetic(db, seed=46)
    reception = world.roles["reception"]
    user = gen.user(
        world.organisation, "orga.frontdesk", PASSWORD, roles=[reception], branches=world.branches
    )
    admin = sign_in(client, world.users["admin"].username)
    headers = sign_in(client, user.username)  # one sign-in for the whole test
    assert client.get(f"{API}/branches", headers=headers).status_code == 403

    def save(codes: list[str]) -> None:
        role = _role(client, admin, reception.id)
        entry = {"role_id": role["id"], "version": role["version"], "permission_codes": sorted(codes)}
        r = client.put(f"{API}/roles/matrix", headers=admin, json=[entry])
        assert r.status_code == 200, r.text

    start = _role(client, admin, reception.id)["permission_codes"]
    save([*start, "admin.branches.view"])
    assert client.get(f"{API}/branches", headers=headers).status_code == 200  # same token
    save(start)
    r = client.get(f"{API}/branches", headers=headers)
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden"

    # A change of the user's roles applies the same way.
    viewer = gen.role(world.organisation, "branch_viewer", ["admin.branches.view"])
    shown = client.get(f"{API}/users/{user.id}", headers=admin).json()
    r = client.patch(
        f"{API}/users/{user.id}",
        headers=admin,
        json={"version": shown["version"], "role_ids": [reception.id, viewer.id]},
    )
    assert r.status_code == 200, r.text
    assert client.get(f"{API}/branches", headers=headers).status_code == 200
    me = client.get(f"{AUTH}/me", headers=headers).json()
    assert "admin.branches.view" in json.dumps(me)
