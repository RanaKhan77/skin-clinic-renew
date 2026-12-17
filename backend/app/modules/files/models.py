"""Stored files (F-01-T06, REQ-NFR-003, TR-BE-16). The bytes live in private storage; this row holds
what the system knows about them. Source for migrated rows: Tbl_PatientDocument (the file part; the
document fields go to patient_document in F-06).
"""

from sqlalchemy import BigInteger, Boolean, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CoreColumns, LegacyTrace, OrgScoped, legacy_index

FILE_CATEGORIES = (
    "clinical_photo",
    "consent",
    "report",
    "document",
    "audio",
    "logo",
    "user_photo",
    # F-04-T3: a doctor's photo and signature (printed on prescriptions); images, private.
    "doctor_photo",
    "doctor_signature",
)


class StoredFile(CoreColumns, OrgScoped, LegacyTrace, Base):
    __tablename__ = "stored_file"

    # Optional: organisation-wide files (the logo) have no branch.
    branch_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("branch.id"), index=True)
    category: Mapped[str] = mapped_column(String(30), nullable=False)
    is_clinical: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false", comment="Viewing it is audited (TR-SEC-06)"
    )
    storage_key: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    preview_key: Mapped[str | None] = mapped_column(
        String(200), comment="Viewing copy of an image, without location or camera data"
    )
    original_name: Mapped[str | None] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(
        String(100), nullable=False, info={"source": "Tbl_PatientDocument.filetype"}
    )
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    linked_table: Mapped[str | None] = mapped_column(String(60))
    linked_id: Mapped[int | None] = mapped_column(BigInteger)
    original_path: Mapped[str | None] = mapped_column(
        Text,
        info={"source": "Tbl_PatientDocument.filepath / imagepath"},
        comment="Path in the current application, kept for tracing migrated files",
    )

    __table_args__ = (
        Index("ix_stored_file_link", "linked_table", "linked_id"),
        legacy_index("stored_file"),
    )
