"""Licence details and warning, branding and ``/auth/me`` (F-02-T04; REQ-ACC-008, REQ-ACC-009;
PRD req. 12, 13). All names are invented.
"""

import io
import time
import uuid

import pytest
from PIL import Image
from sqlalchemy import select

from app.core import settings_stub
from app.devdata.synthetic import Synthetic
from app.modules.audit.models import AuditLog
from app.modules.files.models import StoredFile
from tests.conftest import PASSWORD, sign_in

API = "/api/v1/admin"
ME = "/api/v1/auth/me"


def _png(colour=(30, 120, 200)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (32, 32), colour).save(out, format="PNG")
    return out.getvalue()


def _upload(client, headers, category="logo", data=None, name="logo.png"):
    r = client.post(
        "/api/v1/files",
        headers=headers,
        data={"category": category},
        files={"file": (name, data or _png(), "image/png")},
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _audit(db, table, record_id):
    return db.scalars(
        select(AuditLog)
        .where(AuditLog.table_name == table, AuditLog.record_id == str(record_id))
        .order_by(AuditLog.id)
    ).all()


@pytest.fixture
def admin(client, world):
    return sign_in(client, world.users["admin"].username)


def _user_with(db, world, username, permissions, seed=3):
    """A user of ORGA holding only ``permissions`` (seeds 3+: mobiles distinct from the worlds')."""
    synthetic = Synthetic(db, seed=seed)
    role = synthetic.role(world.organisation, f"only_{username.replace('.', '_')}", permissions)
    return synthetic.user(world.organisation, username, PASSWORD, roles=[role], branches=world.branches[:1])


def _licence(client, headers):
    r = client.get(f"{API}/organisation/licence", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _put_licence(client, headers, **fields):
    body = {"version": _licence(client, headers)["version"], **fields}
    return client.put(f"{API}/organisation/licence", headers=headers, json=body)


def _org_branding(client, headers):
    r = client.get(f"{API}/organisation/branding", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _put_org_branding(client, headers, **fields):
    body = {"version": _org_branding(client, headers)["version"], **fields}
    return client.put(f"{API}/organisation/branding", headers=headers, json=body)


def _put_branch_branding(client, headers, branch_id, **fields):
    current = client.get(f"{API}/branches/{branch_id}/branding", headers=headers)
    assert current.status_code == 200, current.text
    body = {"version": current.json()["version"], **fields}
    return client.put(f"{API}/branches/{branch_id}/branding", headers=headers, json=body)


# --- AC1: licence details and the over-limit warning --------------------------------------------


def test_licence_details_are_saved_and_returned(client, admin):
    r = _put_licence(
        client, admin, licence_holder="Lotus Grove Aesthetics", licence_users_allowed=12,
        licence_branches_allowed=3, support_ends_on="2027-06-30",
    )  # fmt: skip
    assert r.status_code == 200, r.text
    body = _licence(client, admin)
    assert body["licence_holder"] == "Lotus Grove Aesthetics"
    assert body["licence_users_allowed"] == 12
    assert body["licence_branches_allowed"] == 3
    assert body["support_ends_on"] == "2027-06-30"


def test_status_reports_over_when_counts_exceed_the_limits(client, admin, world):
    # The world has three active, unblocked users (admin + one desk per branch) and two branches.
    assert _put_licence(client, admin, licence_users_allowed=2, licence_branches_allowed=1).status_code == 200
    status = client.get(f"{API}/licence-status", headers=admin).json()
    assert status["users_active"] == 3 and status["branches_active"] == 2
    assert status["users_allowed"] == 2 and status["branches_allowed"] == 1
    assert status["over_users"] is True
    assert status["over_branches"] is True


def test_status_is_not_over_at_or_under_the_limits(client, admin):
    assert _put_licence(client, admin, licence_users_allowed=3, licence_branches_allowed=2).status_code == 200
    status = client.get(f"{API}/licence-status", headers=admin).json()
    assert status["over_users"] is False and status["over_branches"] is False


def test_counts_leave_out_blocked_inactive_and_system_users_and_inactive_branches(client, admin, world, db):
    desk = world.users[f"desk_{world.branches[0].code}"]
    desk.is_blocked = True
    world.users[f"desk_{world.branches[1].code}"].is_active = False
    world.branches[1].is_active = False
    system = Synthetic(db, seed=4).user(world.organisation, "orga.system", PASSWORD, roles=[], branches=[])
    system.is_system = True
    db.flush()
    status = client.get(f"{API}/licence-status", headers=admin).json()
    assert status["users_active"] == 1
    assert status["branches_active"] == 1


def test_status_is_not_over_while_the_setting_is_off(client, admin, monkeypatch):
    assert _put_licence(client, admin, licence_users_allowed=1, licence_branches_allowed=1).status_code == 200
    monkeypatch.setitem(settings_stub.DEFAULTS, "licence.warn_over_limit", False)
    status = client.get(f"{API}/licence-status", headers=admin).json()
    assert status["over_users"] is False and status["over_branches"] is False
    assert status["warn_enabled"] is False


def test_status_is_not_over_without_a_limit(client, admin):
    assert (
        _put_licence(client, admin, licence_users_allowed=None, licence_branches_allowed=None).status_code
        == 200
    )
    status = client.get(f"{API}/licence-status", headers=admin).json()
    assert status["over_users"] is False and status["over_branches"] is False
    assert status["warn_enabled"] is True


def test_nothing_is_refused_because_of_the_licence(client, admin):
    assert _put_licence(client, admin, licence_users_allowed=0, licence_branches_allowed=0).status_code == 200
    r = client.post(
        f"{API}/branches",
        headers={**admin, "Idempotency-Key": uuid.uuid4().hex},
        json={"code": "OVER", "name": "Harbour View Clinic", "kind": "clinic"},
    )
    assert r.status_code == 201, r.text
    assert client.get(f"{API}/licence-status", headers=admin).json()["over_branches"] is True


def test_licence_limits_cannot_be_negative(client, admin):
    r = _put_licence(client, admin, licence_users_allowed=-1)
    assert r.status_code == 422


def test_status_is_readable_with_either_view_permission(client, db, world):
    _user_with(db, world, "orga.usersview", ["admin.users.view"])
    _user_with(db, world, "orga.branchview", ["admin.branches.view"], seed=5)
    for username in ("orga.usersview", "orga.branchview"):
        headers = sign_in(client, username)
        assert client.get(f"{API}/licence-status", headers=headers).status_code == 200, username
    desk = sign_in(client, world.users[f"desk_{world.branches[0].code}"].username)
    assert client.get(f"{API}/licence-status", headers=desk).status_code == 403


def test_licence_and_branding_changes_need_the_settings_permission(client, db, world):
    _user_with(db, world, "orga.viewer", ["admin.users.view", "admin.branches.view"])
    viewer = sign_in(client, "orga.viewer")
    branch_id = world.branches[0].id
    assert client.get(f"{API}/organisation/licence", headers=viewer).status_code == 403
    assert client.put(f"{API}/organisation/licence", headers=viewer, json={"version": 1}).status_code == 403
    assert client.put(f"{API}/organisation/branding", headers=viewer, json={"version": 1}).status_code == 403
    r = client.put(f"{API}/branches/{branch_id}/branding", headers=viewer, json={"version": 1})
    assert r.status_code == 403


def test_licence_save_from_an_outdated_copy_is_refused(client, admin):
    version = _licence(client, admin)["version"]
    assert _put_licence(client, admin, licence_users_allowed=5).status_code == 200
    r = client.put(f"{API}/organisation/licence", headers=admin, json={"version": version})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "stale_record"
    r = client.put(f"{API}/organisation/licence", headers=admin, json={"licence_users_allowed": 5})
    assert r.status_code == 422


# --- AC2: branding resolves branch -> organisation in /auth/me -------------------------------------


def test_me_carries_the_organisation_branding_without_branch_overrides(client, admin, world, storage):
    logo_id = _upload(client, admin)
    r = _put_org_branding(
        client, admin, display_name="Lotus Grove", accent_colour="#3A7D5C",
        bill_header_lines="Lotus Grove Aesthetics\nMain Road", logo_file_id=logo_id,
    )  # fmt: skip
    assert r.status_code == 200, r.text
    desk = sign_in(client, world.users[f"desk_{world.branches[0].code}"].username)
    branding = client.get(ME, headers=desk).json()["branding"]
    assert branding["display_name"] == "Lotus Grove"
    assert branding["accent_colour"] == "#3A7D5C"
    assert branding["bill_header_lines"] == "Lotus Grove Aesthetics\nMain Road"
    assert branding["logo_url"].startswith("/api/v1/files/content/")
    assert branding["logo_expires_in"] > 0


def test_me_prefers_the_active_branch_value_field_by_field(client, admin, world, storage, db):
    b1, b2 = world.branches
    org_logo = _upload(client, admin, data=_png((10, 10, 10)))
    branch_logo = _upload(client, admin, data=_png((250, 250, 250)))
    assert _put_org_branding(
        client, admin, display_name="Lotus Grove", accent_colour="#3A7D5C",
        bill_header_lines="Organisation header", logo_file_id=org_logo,
    ).status_code == 200  # fmt: skip
    r = _put_branch_branding(
        client, admin, b2.id, display_name="Lotus Grove Riverside", accent_colour="#AA3355",
        logo_file_id=branch_logo,
    )  # fmt: skip
    assert r.status_code == 200, r.text

    desk2 = sign_in(client, world.users[f"desk_{b2.code}"].username)
    branding = client.get(ME, headers=desk2).json()["branding"]
    assert branding["display_name"] == "Lotus Grove Riverside"
    assert branding["accent_colour"] == "#AA3355"
    assert branding["bill_header_lines"] == "Organisation header"  # not overridden
    # Both logos were uploaded while the admin was in branch 1; the link still opens for branch 2.
    branch_row = storage.get(db.get(StoredFile, branch_logo).preview_key)
    assert client.get(branding["logo_url"]).content == branch_row

    desk1 = sign_in(client, world.users[f"desk_{b1.code}"].username)
    branding = client.get(ME, headers=desk1).json()["branding"]
    assert branding["display_name"] == "Lotus Grove"
    assert branding["accent_colour"] == "#3A7D5C"
    org_row = storage.get(db.get(StoredFile, org_logo).preview_key)
    assert client.get(branding["logo_url"]).content == org_row

    # The admin switching the active branch sees that branch's branding.
    branding = client.get(ME, headers={**admin, "X-Branch-Id": str(b2.id)}).json()["branding"]
    assert branding["display_name"] == "Lotus Grove Riverside"


def test_an_empty_branch_override_means_the_organisations_value(client, admin, world):
    # Verify repair R1 (PRD req. 13): "" or blanks on a branch are "not set", not a value.
    branch = world.branches[0]
    assert _put_org_branding(
        client, admin, display_name="Lotus Grove", bill_header_lines="Organisation header",
    ).status_code == 200  # fmt: skip
    r = _put_branch_branding(client, admin, branch.id, display_name="", bill_header_lines="   ")
    assert r.status_code == 200, r.text
    assert r.json()["display_name"] is None and r.json()["bill_header_lines"] is None
    desk = sign_in(client, world.users[f"desk_{branch.code}"].username)
    branding = client.get(ME, headers=desk).json()["branding"]
    assert branding["display_name"] == "Lotus Grove"
    assert branding["bill_header_lines"] == "Organisation header"


def test_an_empty_organisation_display_name_falls_back_to_its_name(client, admin, world):
    assert _put_org_branding(client, admin, display_name="  ", bill_header_lines="").status_code == 200
    body = _org_branding(client, admin)
    assert body["display_name"] is None and body["bill_header_lines"] is None
    assert client.get(ME, headers=admin).json()["branding"]["display_name"] == world.organisation.name


def test_me_falls_back_to_the_organisation_name_without_branding(client, admin, world):
    branding = client.get(ME, headers=admin).json()["branding"]
    assert branding["display_name"] == world.organisation.name
    assert branding["accent_colour"] is None
    assert branding["logo_url"] is None


def test_sign_in_response_carries_branding(client, admin, world):
    assert _put_org_branding(client, admin, display_name="Lotus Grove").status_code == 200
    r = client.post("/api/v1/auth/login", json={"login": world.users["admin"].username, "password": PASSWORD})
    assert r.json()["user"]["branding"]["display_name"] == "Lotus Grove"


def test_logo_link_expires_and_opens_only_the_logo(client, admin, storage, monkeypatch):
    logo_id = _upload(client, admin)
    other_id = _upload(client, admin, data=_png((1, 2, 3)))
    assert _put_org_branding(client, admin, logo_file_id=logo_id).status_code == 200
    url = client.get(ME, headers=admin).json()["branding"]["logo_url"]
    import jwt

    from app.core.config import get_settings

    claims = jwt.decode(url.rsplit("/", 1)[-1], get_settings().JWT_SECRET, algorithms=["HS256"])
    assert claims["fid"] == logo_id and claims["fid"] != other_id
    monkeypatch.setitem(settings_stub.DEFAULTS, "files.link_minutes", -1)
    expired = client.get(ME, headers=admin).json()["branding"]["logo_url"]
    time.sleep(0.01)
    assert client.get(expired).status_code == 404


def test_a_logo_must_be_a_logo_file(client, admin, storage):
    photo_id = client.post(
        "/api/v1/files",
        headers=admin,
        data={"category": "document"},
        files={"file": ("page.png", _png(), "image/png")},
    ).json()["id"]
    r = _put_org_branding(client, admin, logo_file_id=photo_id)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "invalid_logo"


# --- AC3: accent colour validation -----------------------------------------------------------------


@pytest.mark.parametrize("colour", ["red", "#12345", "#1234567", "#GG0000", "3A7D5C", "#3a7d5"])
def test_accent_colour_must_be_rrggbb(client, admin, world, colour):
    assert _put_org_branding(client, admin, accent_colour=colour).status_code == 422
    assert _put_branch_branding(client, admin, world.branches[0].id, accent_colour=colour).status_code == 422


def test_lower_case_accent_colour_is_accepted(client, admin):
    assert _put_org_branding(client, admin, accent_colour="#3a7d5c").status_code == 200


# --- AC4: isolation --------------------------------------------------------------------------------


def test_another_organisations_branch_answers_404(client, admin, other_world):
    foreign = other_world.branches[0].id
    assert client.get(f"{API}/branches/{foreign}/branding", headers=admin).status_code == 404
    r = client.put(f"{API}/branches/{foreign}/branding", headers=admin, json={"version": 1})
    assert r.status_code == 404


def test_another_organisations_logo_file_answers_404(client, admin, world, other_world, storage):
    other_admin = sign_in(client, other_world.users["admin"].username)
    foreign_logo = _upload(client, other_admin)
    assert _put_org_branding(client, admin, logo_file_id=foreign_logo).status_code == 404
    r = _put_branch_branding(client, admin, world.branches[0].id, logo_file_id=foreign_logo)
    assert r.status_code == 404


def test_licence_and_branding_stay_inside_the_organisation(client, admin, world, other_world):
    other_admin = sign_in(client, other_world.users["admin"].username)
    assert (
        _put_licence(client, other_admin, licence_holder="Other Holder", licence_users_allowed=1).status_code
        == 200
    )
    assert _put_org_branding(client, other_admin, display_name="Other Studio").status_code == 200
    # ORGA sees only its own values and counts.
    assert _licence(client, admin)["licence_holder"] is None
    assert _org_branding(client, admin)["display_name"] is None
    status = client.get(f"{API}/licence-status", headers=admin).json()
    assert status["users_allowed"] is None and status["users_active"] == 3
    assert client.get(ME, headers=admin).json()["branding"]["display_name"] == world.organisation.name
    # ORGB's status counts only ORGB.
    status = client.get(f"{API}/licence-status", headers=other_admin).json()
    assert status["users_active"] == 2 and status["branches_active"] == 1


# --- AC5: audit ------------------------------------------------------------------------------------


def test_licence_and_branding_changes_are_audited(client, admin, world, db):
    assert _put_licence(client, admin, licence_users_allowed=7).status_code == 200
    assert _put_org_branding(client, admin, accent_colour="#112233").status_code == 200
    branch = world.branches[0]
    assert _put_branch_branding(client, admin, branch.id, display_name="Lotus Grove East").status_code == 200
    org_rows = _audit(db, "organisation", world.organisation.id)
    assert any(r.after and r.after.get("licence_users_allowed") == 7 for r in org_rows)
    assert any(r.after and r.after.get("accent_colour") == "#112233" for r in org_rows)
    branch_rows = _audit(db, "branch", branch.id)
    assert any(r.after and r.after.get("display_name") == "Lotus Grove East" for r in branch_rows)
    assert all(r.user_id == world.users["admin"].id for r in org_rows + branch_rows if r.action == "update")
