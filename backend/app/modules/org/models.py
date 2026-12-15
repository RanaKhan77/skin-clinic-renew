"""Organisation and branch (REQ-ACC-004, REQ-ACC-005). Source: tbl_Hospital (Appendix A, 9.13.1).

F-02 adds the screens and services; the columns are complete now so the master load (F-05) has a
place for every source field.
"""

from sqlalchemy import BigInteger, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import (
    CODE_LEN,
    NAME_LEN,
    Base,
    CoreColumns,
    LegacyTrace,
    OrgScoped,
    legacy_index,
)

BRANCH_KINDS = ("clinic", "outside_location")


class Organisation(CoreColumns, LegacyTrace, Base):
    __tablename__ = "organisation"

    code: Mapped[str] = mapped_column(String(CODE_LEN), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(
        String(NAME_LEN), nullable=False, info={"source": "tbl_Hospital.projectname"}
    )
    gstin: Mapped[str | None] = mapped_column(String(15))
    logo_file_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("stored_file.id", use_alter=True, ondelete="RESTRICT"),
        info={"source": "tbl_Hospital.photopath"},
    )


class Branch(CoreColumns, OrgScoped, LegacyTrace, Base):
    __tablename__ = "branch"

    code: Mapped[str] = mapped_column(
        String(CODE_LEN),
        nullable=False,
        info={"source": "tbl_Hospital.branchcode"},
        comment="Prefix of patient numbers (for example TVM)",
    )
    name: Mapped[str] = mapped_column(
        String(NAME_LEN), nullable=False, info={"source": "tbl_Hospital.projectname"}
    )
    kind: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="clinic", comment="clinic or outside_location (D-32)"
    )
    address: Mapped[str | None] = mapped_column(Text, info={"source": "tbl_Hospital.address"})
    gstin: Mapped[str | None] = mapped_column(String(15))
    # STUB(F-04): foreign key to the state master when it is built; place of supply for GST.
    state_id: Mapped[int | None] = mapped_column(BigInteger)
    phone: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(150))
    drug_licence_numbers: Mapped[str | None] = mapped_column(Text, comment="Printed on pharmacy bills")
    time_zone: Mapped[str] = mapped_column(String(50), nullable=False, server_default="Asia/Kolkata")

    __table_args__ = (
        UniqueConstraint("organisation_id", "code"),
        legacy_index("branch"),
    )
