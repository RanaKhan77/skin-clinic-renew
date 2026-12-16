from pydantic import BaseModel, ConfigDict, Field


class SignInRequest(BaseModel):
    login: str = Field(min_length=1, max_length=150, description="Username or mobile number")
    password: str = Field(min_length=1, max_length=200)


class BranchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    code: str
    name: str


class MeBrandingOut(BaseModel):
    """The shell's branding: the active branch's value for each field, else the organisation's
    (REQ-ACC-008). The logo is a signed, expiring link to that one file."""

    display_name: str
    accent_colour: str | None
    bill_header_lines: str | None
    logo_url: str | None
    logo_expires_in: int | None


class MeOut(BaseModel):
    id: int
    username: str
    full_name: str
    organisation_id: int
    must_change_password: bool
    permissions: list[str]
    branches: list[BranchOut]
    active_branch_id: int | None
    idle_lock_minutes: int
    branding: MeBrandingOut


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105 - token kind, not a secret
    expires_in: int
    user: MeOut


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current: str = Field(min_length=1, max_length=200, repr=False)
    new: str = Field(min_length=1, max_length=200, repr=False)
