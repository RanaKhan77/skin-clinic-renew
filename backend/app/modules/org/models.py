"""Organisation and branch (REQ-ACC-004, REQ-ACC-005). Source: tbl_Hospital (Appendix A, 9.13.1).

F-02 adds the screens and services; the columns are complete now so the master load (F-05) has a
place for every source field.
"""

from datetime import date

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import (
    CODE_LEN,
    NAME_LEN,
    Base,
    BranchScoped,
    CoreColumns,
    LegacyTrace,
    OrgScoped,
    legacy_index,
)

BRANCH_KINDS = ("clinic", "outside_location")
ACCENT_LEN = 7  # #RRGGBB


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
    # Branding (F-02, PRD req. 13). Each branch may override these.
    display_name: Mapped[str | None] = mapped_column(String(NAME_LEN), comment="Name shown in the shell")
    accent_colour: Mapped[str | None] = mapped_column(String(ACCENT_LEN), comment="#RRGGBB")
    bill_header_lines: Mapped[str | None] = mapped_column(Text, comment="Printed at the top of bills")
    # Licence details (F-02, PRD req. 12). Exceeding them warns, never blocks (REQ-ACC-009).
    licence_holder: Mapped[str | None] = mapped_column(String(NAME_LEN))
    licence_users_allowed: Mapped[int | None] = mapped_column(Integer)
    licence_branches_allowed: Mapped[int | None] = mapped_column(Integer)
    support_ends_on: Mapped[date | None] = mapped_column(Date)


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
    # Place of supply for GST: the organisation's state master (F-04-T2, A.1 9.13.11).
    state_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("state.id", ondelete="RESTRICT"))
    phone: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(150))
    drug_licence_numbers: Mapped[str | None] = mapped_column(Text, comment="Printed on pharmacy bills")
    time_zone: Mapped[str] = mapped_column(String(50), nullable=False, server_default="Asia/Kolkata")
    # Branding overrides (F-02, PRD req. 13); null = the organisation's value.
    display_name: Mapped[str | None] = mapped_column(String(NAME_LEN), comment="Overrides the organisation's")
    logo_file_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("stored_file.id", use_alter=True, ondelete="RESTRICT"),
        comment="Overrides the organisation's",
    )
    accent_colour: Mapped[str | None] = mapped_column(String(ACCENT_LEN), comment="#RRGGBB; overrides")
    bill_header_lines: Mapped[str | None] = mapped_column(Text, comment="Overrides the organisation's")

    __table_args__ = (
        UniqueConstraint("organisation_id", "code"),
        CheckConstraint("kind IN (" + ", ".join(f"'{k}'" for k in BRANCH_KINDS) + ")", name="kind"),
        legacy_index("branch"),
    )


class Department(CoreColumns, BranchScoped, LegacyTrace, Base):
    """A department or section of a branch (REQ-ACC-001). Source: Tbl_Department (9.13.4)."""

    __tablename__ = "department"

    code: Mapped[str] = mapped_column(String(CODE_LEN), nullable=False, comment="Unique in the branch")
    name: Mapped[str] = mapped_column(
        String(NAME_LEN), nullable=False, info={"source": "Tbl_Department.department"}
    )
    # REQ-DM-004 (F-05-T2): the department is a payment head of the current application.
    is_payment_head: Mapped[bool] = mapped_column(
        Boolean,
        server_default="false",
        nullable=False,
        info={"source": "Tbl_Department.paymentheadstatus"},
    )

    __table_args__ = (
        UniqueConstraint("branch_id", "code"),
        legacy_index("department"),
    )
