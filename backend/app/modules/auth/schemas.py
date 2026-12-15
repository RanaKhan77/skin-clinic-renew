from pydantic import BaseModel, ConfigDict, Field


class SignInRequest(BaseModel):
    login: str = Field(min_length=1, max_length=150, description="Username or mobile number")
    password: str = Field(min_length=1, max_length=200)


class BranchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    code: str
    name: str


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


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105 - token kind, not a secret
    expires_in: int
    user: MeOut
