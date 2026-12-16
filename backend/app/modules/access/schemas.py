"""Request and response shapes for users, blocking and password reset (F-02-T02), and for roles
and the permission matrix (F-02-T03).

Passwords are accepted on the way in only; no response carries one (inv#7).
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.base import CODE_LEN, NAME_LEN


class _In(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


def _blank_to_none(value: str | None) -> str | None:
    return value or None


class UserCreate(_In):
    username: str = Field(min_length=1, max_length=60)
    full_name: str = Field(min_length=1, max_length=NAME_LEN)
    mobile: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=150)
    role_ids: list[int] = Field(min_length=1)
    all_branches: bool = False
    branch_ids: list[int] = Field(default_factory=list)
    default_branch_id: int | None = None
    department_ids: list[int] = Field(default_factory=list)
    # Optional: without it the user cannot sign in until an administrator resets the password.
    temporary_password: str | None = Field(default=None, max_length=200, repr=False)

    _blank = field_validator("mobile", "email")(_blank_to_none)


class UserUpdate(_In):
    """A partial edit: only the fields sent change. ``version`` is the copy the screen loaded."""

    version: int | None = None
    username: str | None = Field(default=None, min_length=1, max_length=60)
    full_name: str | None = Field(default=None, min_length=1, max_length=NAME_LEN)
    mobile: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=150)
    role_ids: list[int] | None = Field(default=None, min_length=1)
    all_branches: bool | None = None
    branch_ids: list[int] | None = None
    default_branch_id: int | None = None
    department_ids: list[int] | None = None

    _blank = field_validator("mobile", "email")(_blank_to_none)

    @field_validator("username", "full_name", "role_ids", "all_branches", "branch_ids", "department_ids")
    @classmethod
    def _required_fields_are_not_cleared(cls, value: object) -> object:
        if value is None:
            raise ValueError("This field cannot be empty")
        return value


class PasswordReset(_In):
    temporary_password: str = Field(min_length=1, max_length=200, repr=False)


class UserOut(BaseModel):
    id: int
    username: str
    full_name: str
    mobile: str | None
    email: str | None
    all_branches: bool
    role_ids: list[int]
    branch_ids: list[int]
    default_branch_id: int | None
    department_ids: list[int]
    is_blocked: bool
    must_change_password: bool
    is_active: bool
    last_sign_in_at: datetime | None
    version: int


# --- Roles and the permission matrix (F-02-T03) -------------------------------------------------


class RoleCreate(_In):
    code: str = Field(min_length=1, max_length=CODE_LEN, pattern=r"^[a-z][a-z0-9_]*$")
    name: str = Field(min_length=1, max_length=NAME_LEN)
    description: str | None = Field(default=None, max_length=500)

    _blank = field_validator("description")(_blank_to_none)


class RoleUpdate(_In):
    """Rename, describe, deactivate or reactivate. The code never changes."""

    version: int | None = None
    name: str | None = Field(default=None, min_length=1, max_length=NAME_LEN)
    description: str | None = Field(default=None, max_length=500)
    is_active: bool | None = None

    _blank = field_validator("description")(_blank_to_none)

    @field_validator("name", "is_active")
    @classmethod
    def _required_fields_are_not_cleared(cls, value: object) -> object:
        if value is None:
            raise ValueError("This field cannot be empty")
        return value


class RoleOut(BaseModel):
    id: int
    code: str
    name: str
    description: str | None
    is_active: bool
    is_seeded: bool
    permission_codes: list[str]
    version: int


class MatrixEntry(_In):
    """One role column of the matrix: the codes it should hold, and the version the screen loaded."""

    role_id: int
    version: int | None = None
    permission_codes: list[str] = Field(max_length=500)


class PermissionOut(BaseModel):
    id: int
    code: str
    description: str


class PermissionGroupOut(BaseModel):
    module: str
    title: str
    permissions: list[PermissionOut]
