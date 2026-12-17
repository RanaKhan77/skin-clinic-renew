"""File upload and viewing (F-01-T06; REQ-NFR-003, TR-BE-16, TR-SEC-06, TR-SEC-08).

- The type is checked from the file's first bytes, not its name or the browser's claim.
- Size is limited by the setting files.max_upload_mb.
- Images get a viewing copy re-encoded without EXIF (no location or camera data). The original
  is kept privately and opens only with the files.original permission.
- Files open only through a short-lived signed link issued after a permission and branch check;
  issuing a link to a clinical file writes an audit entry.
"""

import hashlib
import io
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, Forbidden, NotFound
from app.core.request_context import Actor
from app.core.scoping import ensure_visible
from app.modules.audit.service import record_event
from app.modules.files.models import FILE_CATEGORIES, StoredFile
from app.modules.files.storage import FileStorage, new_key
from app.modules.settings.service import get_setting

IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
PDF = {"application/pdf"}
AUDIO = {"audio/webm", "audio/ogg", "audio/mpeg", "audio/wav", "audio/mp4"}
ALLOWED: dict[str, set[str]] = {
    "clinical_photo": IMAGE_TYPES,
    "consent": IMAGE_TYPES | PDF,
    "report": IMAGE_TYPES | PDF,
    "document": IMAGE_TYPES | PDF,
    "audio": AUDIO,
    "logo": {"image/png", "image/jpeg"},
    "user_photo": IMAGE_TYPES,
    "doctor_photo": IMAGE_TYPES,
    "doctor_signature": IMAGE_TYPES,
}
CLINICAL = {"clinical_photo", "consent", "report", "audio"}
SUFFIX = {
    "image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "application/pdf": ".pdf",
    "audio/webm": ".webm", "audio/ogg": ".ogg", "audio/mpeg": ".mp3", "audio/wav": ".wav",
    "audio/mp4": ".m4a",
}  # fmt: skip
_LINK_ALGORITHM = "HS256"


def sniff_type(data: bytes) -> str | None:
    """Content type from the first bytes of the file."""
    head = data[:16]
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "audio/wav"
    if head.startswith(b"%PDF-"):
        return "application/pdf"
    if head.startswith(b"\x1a\x45\xdf\xa3"):
        return "audio/webm"
    if head.startswith(b"OggS"):
        return "audio/ogg"
    if head.startswith(b"ID3") or head[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return "audio/mpeg"
    if head[4:8] == b"ftyp" and head[8:11] in (b"M4A", b"mp4", b"iso"):
        return "audio/mp4"
    return None


def make_viewing_copy(data: bytes, max_px: int) -> bytes:
    """Re-encode an image without its EXIF block (location, camera, time), upright and size-limited."""
    try:
        with Image.open(io.BytesIO(data)) as source:
            img: Image.Image = ImageOps.exif_transpose(source)
            if img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            img.thumbnail((max_px, max_px))
            out = io.BytesIO()
            img.save(out, format="JPEG", quality=85, optimize=True)  # no exif= argument: nothing kept
            return out.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise AppError("The image could not be read.", code="invalid_image", field="file") from exc


def save_upload(
    db: Session,
    storage: FileStorage,
    actor: Actor,
    *,
    data: bytes,
    original_name: str | None,
    category: str,
    branch_id: int | None,
    linked_table: str | None = None,
    linked_id: int | None = None,
) -> StoredFile:
    """Store a file for the actor's organisation. Features call this with their own linked record."""
    if category not in FILE_CATEGORIES:
        raise AppError("Unknown file category.", code="invalid_category", field="category")
    max_mb = int(get_setting("files.max_upload_mb", organisation_id=actor.organisation_id, db=db))
    if not data:
        raise AppError("The file is empty.", code="empty_file", field="file")
    if len(data) > max_mb * 1024 * 1024:
        raise AppError(f"The file is larger than {max_mb} MB.", code="file_too_large", field="file")
    content_type = sniff_type(data)
    if content_type is None or content_type not in ALLOWED[category]:
        raise AppError("This type of file is not allowed here.", code="file_type_not_allowed", field="file")
    if branch_id is not None and not actor.can_see_branch(branch_id):
        raise Forbidden("You do not have access to this branch.", code="branch_forbidden")

    key = new_key(actor.organisation_id, SUFFIX[content_type])
    preview_key = None
    if content_type in IMAGE_TYPES:
        max_px = int(get_setting("files.preview_max_px", organisation_id=actor.organisation_id, db=db))
        preview = make_viewing_copy(data, max_px)
        preview_key = new_key(actor.organisation_id, ".view.jpg")
        storage.put(preview_key, preview)
    storage.put(key, data)

    row = StoredFile(
        organisation_id=actor.organisation_id,
        branch_id=branch_id,
        category=category,
        is_clinical=category in CLINICAL,
        storage_key=key,
        preview_key=preview_key,
        original_name=(original_name or "")[:255] or None,
        content_type=content_type,
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        linked_table=linked_table,
        linked_id=linked_id,
    )
    db.add(row)
    db.flush()
    return row


@dataclass
class FileLink:
    url: str
    expires_in: int


def issue_link(db: Session, actor: Actor, file_id: int, *, variant: str, api_prefix: str) -> FileLink:
    row = ensure_visible(db.get(StoredFile, file_id), actor)
    if not row.is_active:
        raise NotFound("Record not found.")
    if variant == "original" and row.preview_key is not None and not actor.can("files.original"):
        raise Forbidden("You do not have permission to download the original.")
    minutes = int(get_setting("files.link_minutes", organisation_id=actor.organisation_id, db=db))
    claims = {
        "typ": "file",
        "fid": row.id,
        "var": variant,
        "uid": actor.user_id,
        "exp": datetime.now(UTC) + timedelta(minutes=minutes),
    }
    token = jwt.encode(claims, get_settings().JWT_SECRET, algorithm=_LINK_ALGORITHM)
    if row.is_clinical:
        record_event(
            db, "file_viewed", organisation_id=actor.organisation_id, user_id=actor.user_id,
            branch_id=row.branch_id, table_name="stored_file", record_id=row.id,
            ip_address=actor.ip_address, after={"variant": variant},
        )  # fmt: skip
    db.commit()
    return FileLink(url=f"{api_prefix}/files/content/{token}", expires_in=minutes * 60)


def read_by_link(db: Session, storage: FileStorage, token: str) -> tuple[StoredFile, bytes, str]:
    try:
        claims: dict[str, Any] = jwt.decode(token, get_settings().JWT_SECRET, algorithms=[_LINK_ALGORITHM])
    except jwt.PyJWTError as exc:
        raise NotFound("This link has expired. Open the file again.", code="link_expired") from exc
    if claims.get("typ") != "file":
        raise NotFound("Record not found.")
    row = db.get(StoredFile, int(claims["fid"]))
    if row is None or not row.is_active:
        raise NotFound("Record not found.")
    if claims.get("var") == "original" or row.preview_key is None:
        return row, storage.get(row.storage_key), row.content_type
    return row, storage.get(row.preview_key), "image/jpeg"
