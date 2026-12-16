"""Private file storage (F-01-T06; REQ-NFR-003, TR-BE-16, TR-SEC-06, TR-SEC-08)."""

import io
import time

from PIL import Image
from sqlalchemy import select

from app.modules.audit.models import AuditLog
from app.modules.files.models import StoredFile
from tests.conftest import sign_in

GPS_TAG = 0x8825


def _jpeg_with_location() -> bytes:
    img = Image.new("RGB", (64, 48), (200, 120, 90))
    exif = Image.Exif()
    exif[0x010F] = "SyntheticCam"  # camera make
    exif[GPS_TAG] = {1: "N", 2: (8.0, 30.0, 0.0), 3: "E", 4: (76.0, 57.0, 0.0)}
    out = io.BytesIO()
    img.save(out, format="JPEG", exif=exif)
    return out.getvalue()


def _upload(client, headers, data, category="clinical_photo", name="photo.jpg"):
    return client.post(
        "/api/v1/files",
        headers=headers,
        data={"category": category},
        files={"file": (name, data, "image/jpeg")},
    )


def test_upload_keeps_original_and_makes_a_viewing_copy_without_location(client, world, storage, db):
    headers = sign_in(client, world.users["admin"].username)
    original = _jpeg_with_location()
    assert Image.open(io.BytesIO(original)).getexif().get(GPS_TAG) is not None

    r = _upload(client, headers, original)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["has_viewing_copy"] and body["content_type"] == "image/jpeg"

    row = db.get(StoredFile, body["id"])
    assert row.is_clinical and row.branch_id == world.branches[0].id
    assert storage.get(row.storage_key) == original
    view = Image.open(io.BytesIO(storage.get(row.preview_key)))
    assert not view.getexif(), "viewing copy must carry no EXIF (location, camera)"

    link = client.get(f"/api/v1/files/{row.id}/link", headers=headers).json()
    served = client.get(link["url"])
    assert served.status_code == 200 and served.content == storage.get(row.preview_key)
    assert served.headers["cache-control"] == "private, no-store"
    assert served.headers["x-content-type-options"] == "nosniff"


def test_type_is_checked_from_content_not_name(client, world, storage):
    headers = sign_in(client, world.users["admin"].username)
    r = _upload(client, headers, b"MZ\x90\x00 pretend program", name="photo.jpg")
    assert r.status_code == 400 and r.json()["error"]["code"] == "file_type_not_allowed"
    pdf = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n"
    assert _upload(client, headers, pdf, category="clinical_photo").status_code == 400
    r = _upload(client, headers, pdf, category="report", name="report.pdf")
    assert r.status_code == 201 and not r.json()["has_viewing_copy"]


def test_empty_and_oversized_files_are_refused(client, world, storage, set_setting):
    headers = sign_in(client, world.users["admin"].username)
    assert _upload(client, headers, b"").json()["error"]["code"] == "empty_file"
    set_setting("files.max_upload_mb", 0, organisation_id=world.organisation.id)
    assert _upload(client, headers, _jpeg_with_location()).json()["error"]["code"] == "file_too_large"


def test_upload_needs_permission(client, world, storage):
    headers = sign_in(client, world.users[f"desk_{world.branches[0].code}"].username)
    r = _upload(client, headers, _jpeg_with_location())
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden"


def test_viewing_a_clinical_file_is_audited(client, world, storage, db):
    headers = sign_in(client, world.users["admin"].username)
    file_id = _upload(client, headers, _jpeg_with_location()).json()["id"]
    client.get(f"/api/v1/files/{file_id}/link", headers=headers)
    actions = db.scalars(
        select(AuditLog.action).where(
            AuditLog.table_name == "stored_file", AuditLog.record_id == str(file_id)
        )
    ).all()
    assert "insert" in actions and "file_viewed" in actions


def test_other_branch_and_organisation_cannot_open_the_file(client, world, other_world, storage, db):
    a1, a2 = world.branches
    admin = sign_in(client, world.users["admin"].username)
    # Upload into branch 2 (admin holds every branch).
    file_id = client.post(
        "/api/v1/files",
        headers={**admin, "X-Branch-Id": str(a2.id)},
        data={"category": "clinical_photo"},
        files={"file": ("p.jpg", _jpeg_with_location(), "image/jpeg")},
    ).json()["id"]
    # A branch-1 user given the view permission still cannot see a branch-2 file.
    from app.modules.access.models import Permission, RolePermission

    desk_role = world.roles["front_desk"]
    perm = db.scalar(select(Permission).where(Permission.code == "files.view"))
    db.add(RolePermission(organisation_id=world.organisation.id, role_id=desk_role.id, permission_id=perm.id))
    db.flush()
    desk = sign_in(client, world.users[f"desk_{a1.code}"].username)
    assert client.get(f"/api/v1/files/{file_id}/link", headers=desk).status_code == 404
    other = sign_in(client, other_world.users["admin"].username)
    assert client.get(f"/api/v1/files/{file_id}/link", headers=other).status_code == 404


def test_original_needs_its_own_permission(client, world, storage, db):
    from app.modules.access.models import Permission, RolePermission

    headers = sign_in(client, world.users["admin"].username)
    file_id = _upload(client, headers, _jpeg_with_location()).json()["id"]
    assert client.get(f"/api/v1/files/{file_id}/link?variant=original", headers=headers).status_code == 200
    perm = db.scalar(select(Permission).where(Permission.code == "files.original"))
    rp = db.scalar(
        select(RolePermission).where(
            RolePermission.permission_id == perm.id, RolePermission.role_id == world.roles["admin"].id
        )
    )
    rp.is_active = False
    db.flush()
    r = client.get(f"/api/v1/files/{file_id}/link?variant=original", headers=headers)
    assert r.status_code == 403


def test_links_expire_and_cannot_be_forged(client, world, storage, set_setting):
    headers = sign_in(client, world.users["admin"].username)
    file_id = _upload(client, headers, _jpeg_with_location()).json()["id"]
    set_setting("files.link_minutes", -1, organisation_id=world.organisation.id)
    url = client.get(f"/api/v1/files/{file_id}/link", headers=headers).json()["url"]
    time.sleep(0.01)
    assert client.get(url).status_code == 404
    assert client.get("/api/v1/files/content/not.a.token").status_code == 404


def test_storage_keys_cannot_escape_the_folder(storage):
    import pytest

    with pytest.raises(ValueError):
        storage.get("../../etc/passwd")


def test_health_reports_storage(client, storage):
    assert client.get("/api/v1/health").json()["checks"]["storage"] == "ok"


def test_viewing_copy_size_follows_the_organisation_setting(client, world, storage, db, set_setting):
    """F-03 correction F1 (REQ-SET-003): a stored files.preview_max_px applies to the next upload."""
    from app.modules.files.models import StoredFile

    set_setting("files.preview_max_px", 300, organisation_id=world.organisation.id)
    headers = sign_in(client, world.users["admin"].username)
    out = io.BytesIO()
    Image.new("RGB", (600, 400), (90, 140, 200)).save(out, format="JPEG")
    r = _upload(client, headers, out.getvalue())
    assert r.status_code == 201, r.text
    row = db.get(StoredFile, r.json()["id"])
    preview = Image.open(io.BytesIO(storage.get(row.preview_key)))
    assert max(preview.size) == 300, preview.size
