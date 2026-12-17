"""Users, roles and permissions (REQ-ACC-003). Sources: tbl_Login, tbl_Usertype (Appendix A, 9.13.3).

F-01 builds the tables and the sign-in check; F-02 builds their admin screens and the seeded
role x action matrix.
"""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, ForeignKey, Index, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import (
    CODE_LEN,
    NAME_LEN,
    Base,
    CoreColumns,
    LegacyTrace,
    OrgScoped,
    Rate,
    legacy_index,
)


class AppUser(CoreColumns, OrgScoped, LegacyTrace, Base):
    __tablename__ = "app_user"
    __audit_masked__ = ("password_hash",)

    username: Mapped[str] = mapped_column(String(60), nullable=False, info={"source": "tbl_Login.username"})
    full_name: Mapped[str] = mapped_column(
        String(NAME_LEN), nullable=False, info={"source": "tbl_Login.name"}
    )
    mobile: Mapped[str | None] = mapped_column(String(20))
    email: Mapped[str | None] = mapped_column(String(150))
    # REQ-DM-010: only a one-way hash (Argon2id). Null = no usable password yet (cannot sign in).
    password_hash: Mapped[str | None] = mapped_column(
        String(255), info={"source": "tbl_Login.password (hashed in the final run only)"}
    )
    must_change_password: Mapped[bool] = mapped_column(Boolean, server_default="false", nullable=False)
    is_blocked: Mapped[bool] = mapped_column(Boolean, server_default="false", nullable=False)
    all_branches: Mapped[bool] = mapped_column(
        Boolean, server_default="false", nullable=False, comment="Managers: every branch (REQ-ACC-004)"
    )
    failed_sign_ins: Mapped[int] = mapped_column(Integer, server_default="0", nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column()
    last_sign_in_at: Mapped[datetime | None] = mapped_column(info={"source": "tbl_Login.lastlog"})
    is_employee: Mapped[bool] = mapped_column(
        Boolean, server_default="false", nullable=False, info={"source": "tbl_Login.employeestatus"}
    )
    employee_code: Mapped[str | None] = mapped_column(String(CODE_LEN), info={"source": "tbl_Login.empid"})
    # The doctor this user is (F-04-T3): one user per doctor, set from the doctor form.
    doctor_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("doctor.id", ondelete="RESTRICT"), info={"source": "tbl_Login.docid"}
    )
    photo_file_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("stored_file.id", ondelete="RESTRICT"), info={"source": "tbl_Login.photopath"}
    )
    is_system: Mapped[bool] = mapped_column(
        Boolean,
        server_default="false",
        nullable=False,
        comment="System account (for example the migration user); cannot sign in",
    )

    __table_args__ = (
        Index("uq_app_user_username", func.lower(username), unique=True),
        Index("uq_app_user_mobile", "mobile", unique=True, postgresql_where=mobile.isnot(None)),
        Index("uq_app_user_doctor_id", "doctor_id", unique=True, postgresql_where=doctor_id.isnot(None)),
        legacy_index("app_user"),
    )


class Role(CoreColumns, OrgScoped, LegacyTrace, Base):
    __tablename__ = "role"

    code: Mapped[str] = mapped_column(String(CODE_LEN), nullable=False)
    name: Mapped[str] = mapped_column(String(NAME_LEN), nullable=False, info={"source": "tbl_Usertype.utype"})
    description: Mapped[str | None] = mapped_column(String(500))
    discount_limit_percent: Mapped[Decimal | None] = mapped_column(Rate, comment="D-28")

    __table_args__ = (UniqueConstraint("organisation_id", "code"), legacy_index("role"))


class Permission(Base):
    """The list of actions comes from code (app.core.permissions); synced into this table."""

    __tablename__ = "permission"
    __audited__ = False

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    code: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    module: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true", nullable=False)


class UserRole(CoreColumns, OrgScoped, Base):
    __tablename__ = "user_role"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("app_user.id"), nullable=False, index=True)
    role_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("role.id"), nullable=False, index=True, info={"source": "tbl_Login.usertype"}
    )
    __table_args__ = (UniqueConstraint("user_id", "role_id"),)


class RolePermission(CoreColumns, OrgScoped, Base):
    __tablename__ = "role_permission"

    role_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("role.id"), nullable=False, index=True)
    permission_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("permission.id"), nullable=False)
    __table_args__ = (UniqueConstraint("role_id", "permission_id"),)


class UserBranch(CoreColumns, OrgScoped, Base):
    __tablename__ = "user_branch"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("app_user.id"), nullable=False, index=True)
    branch_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("branch.id"), nullable=False, info={"source": "tbl_Login.branchid"}
    )
    is_default: Mapped[bool] = mapped_column(Boolean, server_default="false", nullable=False)
    __table_args__ = (UniqueConstraint("user_id", "branch_id"),)


class UserDepartment(CoreColumns, OrgScoped, Base):
    """A department a user works in; it belongs to one of the user's branches (REQ-ACC-002)."""

    __tablename__ = "user_department"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("app_user.id"), nullable=False, index=True)
    department_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("department.id"), nullable=False)
    __table_args__ = (UniqueConstraint("user_id", "department_id"),)
