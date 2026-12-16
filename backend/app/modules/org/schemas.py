"""Request and response shapes for branches, outside locations and departments (F-02-T01), licence
and branding (F-02-T04)."""

from datetime import date

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.base import CODE_LEN, NAME_LEN
from app.modules.org.models import BRANCH_KINDS


def _known_kind(value: str | None) -> str | None:
    if value is not None and value not in BRANCH_KINDS:
        raise ValueError(f"Kind must be one of {', '.join(BRANCH_KINDS)}")
    return value


class _In(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class _Patch(_In):
    """A partial edit: only the fields sent change. ``version`` is the copy the screen loaded."""

    version: int | None = None

    @field_validator("code", "name", "kind", "is_active", check_fields=False)
    @classmethod
    def _required_fields_are_not_cleared(cls, value: object) -> object:
        if value is None:
            raise ValueError("This field cannot be empty")
        return value


class BranchCreate(_In):
    code: str = Field(min_length=1, max_length=CODE_LEN)
    name: str = Field(min_length=1, max_length=NAME_LEN)
    kind: str = "clinic"
    address: str | None = None
    gstin: str | None = Field(default=None, max_length=15)
    state_id: int | None = None
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=150)
    drug_licence_numbers: str | None = None

    _kind = field_validator("kind")(_known_kind)


class BranchUpdate(_Patch):
    code: str | None = Field(default=None, min_length=1, max_length=CODE_LEN)
    name: str | None = Field(default=None, min_length=1, max_length=NAME_LEN)
    kind: str | None = None
    address: str | None = None
    gstin: str | None = Field(default=None, max_length=15)
    state_id: int | None = None
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=150)
    drug_licence_numbers: str | None = None
    is_active: bool | None = None

    _kind = field_validator("kind")(_known_kind)


class BranchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    code: str
    name: str
    kind: str
    address: str | None
    gstin: str | None
    state_id: int | None
    phone: str | None
    email: str | None
    drug_licence_numbers: str | None
    time_zone: str
    is_active: bool
    version: int


class BranchOptionsOut(BaseModel):
    """What the branch form may offer: outside locations only while the setting is on."""

    kinds: list[str]
    outside_enabled: bool


class DepartmentCreate(_In):
    code: str = Field(min_length=1, max_length=CODE_LEN)
    name: str = Field(min_length=1, max_length=NAME_LEN)


class DepartmentUpdate(_Patch):
    code: str | None = Field(default=None, min_length=1, max_length=CODE_LEN)
    name: str | None = Field(default=None, min_length=1, max_length=NAME_LEN)
    is_active: bool | None = None


class DepartmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    branch_id: int
    code: str
    name: str
    is_active: bool
    version: int


# --- Licence and branding (F-02-T04; REQ-ACC-008, REQ-ACC-009; PRD req. 12, 13) -------------------

ACCENT_PATTERN = r"^#[0-9A-Fa-f]{6}$"


class _Put(_In):
    """A whole-record save: every field is replaced (an omitted field is cleared). ``version`` is
    the copy the screen loaded (inv#11)."""

    version: int | None = None


class LicenceIn(_Put):
    licence_holder: str | None = Field(default=None, max_length=NAME_LEN)
    licence_users_allowed: int | None = Field(default=None, ge=0)
    licence_branches_allowed: int | None = Field(default=None, ge=0)
    support_ends_on: date | None = None


class LicenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    licence_holder: str | None
    licence_users_allowed: int | None
    licence_branches_allowed: int | None
    support_ends_on: date | None
    version: int


class LicenceStatusOut(BaseModel):
    """Counts against the licence. ``over_*`` is false while the warning setting is off or no
    limit is set; nothing is ever refused because of it (REQ-ACC-009)."""

    licence_holder: str | None
    support_ends_on: date | None
    users_active: int
    users_allowed: int | None
    branches_active: int
    branches_allowed: int | None
    over_users: bool
    over_branches: bool
    warn_enabled: bool


class BrandingIn(_Put):
    """Organisation branding, or a branch's overrides (null = the organisation's value)."""

    display_name: str | None = Field(default=None, max_length=NAME_LEN)
    logo_file_id: int | None = None
    accent_colour: str | None = Field(default=None, pattern=ACCENT_PATTERN)
    bill_header_lines: str | None = None

    @field_validator("display_name", "bill_header_lines")
    @classmethod
    def _blank_means_not_set(cls, value: str | None) -> str | None:
        # Already stripped (str_strip_whitespace): "" means "not set", so a branch then shows the
        # organisation's value and the organisation its name (PRD req. 13).
        return value or None


class BrandingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    display_name: str | None
    logo_file_id: int | None
    accent_colour: str | None
    bill_header_lines: str | None
    version: int
